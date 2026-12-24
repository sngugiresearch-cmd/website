# An RL Environment Where C Code Has to Be Proved, Not Just Tested

A common approach to generating reward for coding is to use a test suite, where the environment runs the model's code on a selection of inputs. This environment uses formal verification instead. The agent is given a C function with an ACSL specification and an empty body, and its task is to write a body that matches the specification. The code is then passed to Frama-C, which generates a set of proof obligations for the function's expected behaviour as well as runtime safety conditions (eg no integer overflow), and the environment translates Frama-C's proof report into reward and feedback.

My idea is that there are already built formal verification tools, even though not complete, and I would identify some which you could argue are full for a particular language and make environments for them. Here the tool is Frama-C and the language is C.

This is one of the tasks.

```c
/*@ requires x <= 2147483646;
    assigns \nothing;
    ensures \result == x + 1;
*/
int increment_bounded(int x) {
  // TODO: complete
}
```

`return x + 1;` gets full reward, since the prover shows it's correct for every `int` that the `requires` line allows. `return x;` (the wrong body stored with this task) parses and compiles fine but fails the proof.

It is a public alpha with 64 small tasks, and the Frama-C judge runs in a container. However the reward can currently be gamed. An audit on 26 September found that an assumption written inside the function body, or a writable verifier executable in the agent's container, can give full reward to incorrect code, and neither is fixed in the current code. So a policy trained on this reward could learn to exploit them.

## How the proof works

The commented part before the function is a contract, written in a language called [ACSL](https://frama-c.com/acsl.html). As it is syntactically a standard C comment it is ignored by standard C tools, but Frama-C can use it to verify the function against its contract. `requires` is what is guaranteed to hold when the function is called, `ensures` is what the implementation has to satisfy and `assigns` is the memory the function is allowed to modify (here `\nothing`, so it can't modify any memory).

Even in this simple case the verification is not trivial, as integers in C are not mathematical integers and `x + 1` can overflow (2147483646 is `INT_MAX - 1`, so the `requires` line is what rules that out). In Frama-C the [WP plugin](https://frama-c.com/fc-plugins/wp.html) (for weakest preconditions) turns the program and its contract into verification conditions and calls automated provers on them. It works by reasoning backwards from the desired result, so for `return x + 1;` the post-condition becomes `x + 1 == x + 1`, which is trivially true, and for `return x;` it becomes `x == x + 1` which is false for every input. The [RTE plugin](https://frama-c.com/fc-plugins/rte.html) adds the runtime error checks (overflow, invalid memory accesses etc.) as extra goals. The judge pins Frama-C 33.0, Why3 1.8.2, Alt-Ergo 2.6.3 and Z3 4.8.12.

Of course all of this is still relative to the specification. It's still up to us to make sure that the specification is what we want (there's an example of a weak one in the CASP data below). The trusted computing base includes Frama-C's models and verification condition generator, Why3, the provers, the container and the environment's result parser, and this release doesn't verify any of those itself.

## The reward

A candidate that doesn't even parse is not the same as one that has discharged every proof obligation except showing that some arithmetic doesn't overflow, so the reward is staged.

```text
0.10 * parse_compile_and_nonempty_goal_gate
+ 0.50 * proved_verification_condition_fraction
+ 0.20 * all_goals_fully_proved
+ 0.20 * proof_gated_fixed_contract_integrity
```

The first term needs the candidate to parse and compile, the report to have at least one goal and the process to exit cleanly. The second is the fraction of proof obligations proved. If the contract or any code outside the target function body has been changed all four terms are zero, and this is checked before the source ever reaches Frama-C. So for example a clean report with 8 of 10 obligations proved gets 0.5, and 1.0 needs every goal proved with no failures or timeouts. A proof that times out can still get the partial credit but never the last two terms, and it isn't cached.

For the current tasks the last two terms are the same check, so a full proof is worth 0.4 on top of the partial credit. The code is in [`taskset.py`](https://github.com/stanleyngugi/formally-verified-code-rl/blob/main/environments/acsl-c/src/acsl_c/taskset.py).

Tasks run on Prime Intellect's [Verifiers v1 API](https://github.com/PrimeIntellect-ai/verifiers/tree/b2e4e8157783b2c0dffc7821044c87f29f1c3ccf/verifiers/v1), and the scoring is tied to the task, so changing the search procedure does not change the contract the code needs to satisfy. In single-turn mode the model returns the completed file. In agentic mode the skeleton is written to `solution.c` along with a `verify.sh` the agent can run for feedback. Whatever is in `solution.c` at the end gets scored by the environment's own runner (the [included config](https://github.com/stanleyngugi/formally-verified-code-rl/blob/main/environments/acsl-c/configs/agentic_eval_v0_9.toml) uses the bash harness with 8 turns and 16,384 tokens).

## What isn't fixed yet

These came out of the 26 September audit, and both are still there in the latest code.

- The check that the contract and surrounding code are unchanged only looks outside the function body. So the agent can write an assumption inside the body, which WP takes as true without proving it, and an incorrect body then gets full reward. This works in single-turn and agentic mode.
- In agentic mode the final score is computed in the agent's own container. The Frama-C install there is owned by the user the agent runs as, so an agent with a bash tool can replace `frama-c` with something that reports a full proof.

Adding trivial assertions in the body also adds easy goals, which inflates the 0.50 partial credit term. The next phase of hardening should separate body-level proof assumptions from the final judging, and the final judging logic should not be part of the state the agent can write to. The release numbers further down predate this audit and don't show that any of these cases are blocked.

## The tasks

I used two different corpora of problems.

The public one is Core-v1, a project-authored pack of 64 tasks. The pack was generated by a coding agent, and every task is written out in one [generator script](https://github.com/stanleyngugi/formally-verified-code-rl/blob/main/environments/acsl-c/scripts/build_core_v1.py) (it started as 16 tasks and was extended to 64 once those passed). Each task has a contract, a reference body and a known incorrect body as a negative control. They are all small, mostly bounded arithmetic and branches (min, max, clamp, sign etc.) plus some pointer writes and array accesses, and none of them have loops so nothing needs a loop invariant yet. The split is 33 train, 15 validation and 16 test, with related tasks kept in the same split to prevent leakage from trivial transformations (renaming variables, changing constants). Train is all scalar tasks and every pointer and array task is in test. The tasks have been machine-reviewed and machine-verified but not reviewed by a human expert yet. The [dataset card](https://github.com/stanleyngugi/formally-verified-code-rl/blob/main/environments/acsl-c/data/packs/core-v1/README.md) has the schema, and any pack in the same format can be loaded instead of Core-v1.

For early research I took CASP, a dataset of C programs annotated with ACSL specifications that had already been verified against their implementations ([paper](https://arxiv.org/abs/2508.18798)). I re-ingested it by replaying it against my own pinned copy of the verifier, and then turned each program into a completion task by removing the target function body and retaining the contract, signature, declarations and surrounding code. 399 of the programs re-verified (out of the 464 in the copy I used), and 61 of those still proved when their bodies were replaced with trivial stubs. Ex: a `max(a, b)` whose spec only says `\result >= a && \result >= b` is proved by `return INT_MAX;`. These were left out. Note that a contract that is not logically vacuous can still be fulfilled by a trivial implementation. CASP doesn't have enough provenance information to be sure redistribution is permitted for every example, so the 316 tasks that passed all the checks stay a separate research corpus and aren't released.

The proof result depends on more than the source file. During development a CASP reference with 112 proof goals timed out during one replay with 4 workers and passed in the other runs. Another failed to discharge one obligation with a 20s limit per goal and passed with 60s. So a task is only admitted if it passes serial replay with the declared 20s timeout.

## What has been run

These are from the v0.1.7 release on 13 September, before the audit.

| Check | Result |
| --- | --- |
| Public tasks (train/validation/test) | 64 (33/15/16) |
| Reference bodies fully proved | 64/64 |
| Proof obligations discharged | 296/296 (84/84 runtime error goals) |
| Wrong bodies denied a full proof (Qed only) | 64/64 |
| Solver timeouts | 0 |
| Automated tests passed | 57 |

The wrong bodies were checked with only the Qed simplifier built into WP. With the external provers the reward uses (Alt-Ergo and Z3 at 20s) none of them got a full proof either, but they timed out on the invalid goals instead of failing cleanly. So in training a wrong body can show up as a solver timeout rather than a failed goal, which still gets no full proof credit but costs the whole timeout and isn't cached. The [evidence file](https://github.com/stanleyngugi/formally-verified-code-rl/blob/main/environments/acsl-c/artifacts/core-v1-public-release-evidence.json) has the hashes.

There has also been an early end-to-end engineering run with Qwen2.5-Coder-1.5B on an RTX A4000, 12 steps of GRPO (about 190 episodes) all the way from model generations through Frama-C to optimiser updates, without scoring errors. The batch reward went from 0.375 to 0.875. However this was on an earlier version (CASP tasks with a binary full proof reward), the task order was correlated with difficulty and no checkpoint was saved, so it was more a sanity check that the whole run can work ([run notes](https://github.com/stanleyngugi/formally-verified-code-rl/blob/main/docs/RUN_RESULTS.md)). There is no learning result on Core-v1 yet.

## Related work and next steps

[VeCoGen](https://arxiv.org/abs/2411.19275) already generates and iteratively improves C programs with formal feedback, and [Re:Form](https://arxiv.org/abs/2507.16331) explores RL guided by a verifier in Dafny. An interesting future direction is to have the agent provide the specification (in the form of ACSL contracts), and then to subject those specifications to a review process.

## Try it

The source and evidence are on [GitHub](https://github.com/stanleyngugi/formally-verified-code-rl), the environment is on the [Prime Environments Hub](https://app.primeintellect.ai/dashboard/environments/stanley-ngugi/formally-verified-c) and Core-v1 is on [Hugging Face](https://huggingface.co/datasets/stan4u/formally-verified-c-core-v1). It needs Python 3.11 to 3.13.

```bash
prime env install stanley-ngugi/formally-verified-c@0.1.7
```

The judge image is pinned by digest in the [README](https://github.com/stanleyngugi/formally-verified-code-rl/blob/main/environments/acsl-c/README.md).
