# Grading Mathematical Answers Without Answer Keys

MathCheck is an RL environment where, instead of comparing a generated answer `a` to a reference answer `a*`, the idea is to compare it to the specification of the problem, which the environment owns and freezes before the model sees the task. The model returns an integer or a complete finite certificate, and trusted code constructs and executes the corresponding checking obligation in Lean (reward 1 if it passes, 0 otherwise).

This is a somewhat different motivation from the work on relaxing exact string match in graders (eg [Math-Verify](https://github.com/huggingface/Math-Verify), which aims to deal with cases like the provided answer being 33 and the reference answer being 33.00). That is useful, but assumes one has reference answers.

It only covers a restricted class of bounded problems, and it remains an empirical question how well these rewards work for training (no policy has been trained on it yet, and the default tasks are close to solved by the models it has been run with). The environment is [mathcheck-rl](https://github.com/stanleyngugi/mathcheck-rl) (also on the [Prime Hub](https://app.primeintellect.ai/dashboard/environments/stanley-ngugi/mathcheck-rl)) and the Lean checking under it is [mathcheck-engine](https://github.com/stanleyngugi/mathcheck-engine), both MIT.

## An example

Find the least x in [0, 30) such that x % 3 == 2 and x % 5 == 1 (the range is half-open, so 0 is included and 30 isn't). The environment stores only the specification

```json
{"specification": {"kind": "minimum", "expression": "x%3 == 2 and x%5 == 1", "start": 0, "stop": 30}}
```

Note that there is no expected answer. The prompt the model gets is rendered from the specification

````text
Find the least integer x with 0 <= x < 30 satisfying `x%3 == 2 and x%5 == 1`. You may show your working first. End your reply with exactly one ```json code block containing an object of the form `{"answer": <nonnegative integer>}`, with no text after it. The candidate is checked by computation against the full stated bounded specification. Do not include or alter the checker specification.
````

so the reply can show working but has to end with a `json` code block like `{"answer": 11}`.

The expression x%3 == 2 and x%5 == 1 has two solutions in [0, 30) (namely 11 and 26) so checking the congruences isn't enough. Where did the new information come in? It came in from the word "least". To accept an answer a, the checker has to show

$$
0 \le a < 30 \land P(a) \land \forall x \in \mathbb{Z} \cap [0,30),\; x<a \Rightarrow \neg P(x)
$$

where P is the predicate. These are the results for this task from the last control run against Lean 4.23.0.

| Submission | Meaning | Status | Reward |
|---|---|---|---|
| `{"answer": 11}` | Feasible and least | `checked_success` | 1 |
| `{"answer": 26}` | Feasible but not least | `mathematical_rejection` | 0 |
| `{"answer": 12}` | Fails the predicate | `mathematical_rejection` | 0 |

Note that the model is not asked to state or prove a theorem! It only supplies the number, and the predicate and bounds stay with the environment. If the reply doesn't end with exactly one `json` block with the right fields (text after it, a second block, duplicate keys, extra fields, a boolean or 33.00 where an integer is expected) it gets `invalid_input` and Lean is never run.

Also the acceptance rule only shows that 11 is the least in [0, 30), it does not show it is the least element without the range restriction.

But is it really without an answer key? To check the answer it does roughly the same amount of work as it would to compute the answer in the first place, and when it comes to choosing the correct rule and bounds this is certainly supervised. So in a way it's almost the same, but the thing that must be trusted has changed from the answer to the specification. The point is to not need to prepare and store answers in advance, and constructing the specification is still work.

## Pairs and complete certificates

Some tasks ask for every pair in a finite rectangle that satisfies a relation. Ex: all (x, y) in [0, 5) × [0, 5) with x < y and x + y = 4. The answer is (0, 4) and (1, 3), submitted as the count plus the full list

```json
{"answer": 2, "pairs": [[0, 4], [1, 3]]}
```

If only `[[0, 4]]` is given it is a valid witness but not a complete answer, and claiming there is only one pair (answer = 1) doesn't contradict itself, but it's still wrong. So the checker builds the entire relation over the rectangle in Lean, checks the submitted list is exactly equal to it and checks the count equals its length.

| Submission | Result |
|---|---|
| Both pairs, count 2 | Accepted |
| Only `(0, 4)`, count 1 | Rejected (valid witness, incomplete relation) |
| Both pairs, count 1 | Rejected (wrong count) |
| Unsorted or repeated pairs | `invalid_input`, Lean isn't run |

Here "certificate" means the entirety of the data of the answer, not necessarily something that is shorter or is verified with an algorithm that's faster than one that simply re-computes the answer. Beyond the rectangle no statement is made.

## What's supported

The reason it is this small is because right now it is supposed to be small enough to inspect. A task can ask for

- the exact value of an integer expression,
- the sum of an expression over a range,
- how many x in a range satisfy a predicate,
- the least x in a range that satisfies a predicate,
- all pairs in a rectangle that satisfy a relation, with the count.

The expressions look like Python (integer arithmetic, comparisons, and/or/not, powers with a literal exponent up to 16, and // and % by a positive literal) but they are not evaluated with Python's eval, they are parsed and translated by trusted code. Division of rationals and implicit rounding is not supported (yet?). A range can have at most 10,000 values, a rectangle at most 10,000 points, and answers have to be non-negative integers below 10**1000. Negative values can exist within expressions, but if a problem requires a negative number as an answer then a different submission schema will be needed. There is also no way to submit a "no solution" answer for a minimum, so minimum tasks are only generated where a solution exists. Real or rational answers, geometry, symbolic answers and anything unbounded are out of scope.

## How the check works

MathCheck Engine turns the specification and the answer into a Lean file. The expression goes through a restricted translator, which uses Python's parser but only translates a small set of syntax trees and raises an error on function calls, attributes, unknown names or floats, and the result is plugged into a shared template. For a count task (how many x in [1, 100) have x%3 == 0, with the submitted answer 33) the generated core is this ([full file](https://github.com/stanleyngugi/mathcheck-engine/blob/main/examples/generated_count.lean), whitespace added here)

```lean
def problem_spec (ans : Nat) : Bool := decide (
  ((List.range 99).filter (fun i =>
    let x := i + 1;
    decide ((((Int.ofNat x) % (3 : Int)) = (0 : Int)))
  )).length = ans
)

def f (_n : Nat) : Nat := if problem_spec 33 then 1 else 0

def expected : Array Nat := #[1]

theorem verify :
  (Array.range expected.size).all (fun n => f n == expected[n]!) = true := by
  native_decide
```

It builds the list 0 to 98, adds 1 to each element to get 1 to 99, filters for the predicate and compares the length to the answer. `f` returns 1 only if 33 passes, the theorem says it does, and `native_decide` proves the theorem by compiling and running the decision procedure. The `#[1]` is the same for every task, so the 33 only appears in the check generated for this submission and isn't stored anywhere.

When the answers become large, it becomes a problem to represent the lists of pairs directly in the Lean source. In a size sweep the largest pair certificates (9,999 pairs) hit the 120 second timeout, so pairs are now passed in as a string like `0,4;1,3` which a small Lean function decodes. The same trials then took about half a second ([original run](https://github.com/stanleyngugi/mathcheck-engine/blob/main/evaluation_records/public_v1_computational_sweep.jsonl), [re-run](https://github.com/stanleyngugi/mathcheck-engine/blob/main/evaluation_records/public_v1_computational_sweep_fixed.jsonl), historical records and not controlled for speedup).

## What a pass does and doesn't show

A passing check shows the answer satisfies the encoded specification over the whole finite domain, it doesn't show that the specification is what the question in words meant. There are three separate claims, which are connected by the links in the chain

| Claim | How the link is established |
|---|---|
| The answer satisfies the generated Lean proposition | The native Lean check, assuming its trust model holds |
| The proposition faithfully implements the specification | The Python translator and templates are tested, but not formally verified |
| The specification matches the original question | Whoever writes the specification, nothing in MathCheck checks it |

The first link also isn't kernel-only. According to the [Lean reference (v4.23.0)](https://lean-lang.org/doc/reference/4.23.0/Tactic-Proofs/Tactic-Reference/#native_decide) `native_decide` uses `Lean.ofReduceBool`, which as the name suggests brings the Lean compiler and native execution into the trusted base.

It's true that all of the current checks can be implemented in Python (exhaustive counts, leastness, list equality etc.). The reason to even explore Lean is that the obligation itself is a formal statement in Lean, so it may be possible to write a theorem about some aspects of the checker that ties the links above together. This doesn't mean that what's done here is better or even as good as it could be done in, say, Python.

There is a separate evaluator written in Python as well, which is never used for the reward, so the two can be compared. In the last full run against Lean, 29 controls (correct answers, nearby wrong ones and edge cases like negative floor division) all agreed between Python and Lean with no operational errors. Lean took about 1 second per check against 0.2 milliseconds for Python (medians, in a VM). This can help find bugs and show that the two agree, but it does not prove the implementations are correct.

## A wrong answer vs a broken checker

Incorrect answers and a missing compiler both deny reward, but they are not equivalent from an experimental standpoint. A reward of 0 when a worker is not available shouldn't be used to train a model on its maths abilities, so every verdict carries a status.

| Status | Meaning |
|---|---|
| `checked_success` | Lean ran and accepted the encoded check |
| `mathematical_rejection` | Lean ran and reported the proposition is false |
| `invalid_input` | Parsing or validation failed, Lean wasn't run |
| `operational_error` | Timeout, toolchain, isolation or process failure |

An exit code of 1 from Lean isn't enough for a rejection. The engine only returns `mathematical_rejection` when it recognises the complete `native_decide` diagnostic saying the proposition is false (the format comes from Lean's own [regression test](https://github.com/leanprover/lean4/blob/v4.23.0/tests/lean/run/decideNative.lean)). Anything else (unrecognised diagnostics, mixed errors, truncated output, timeouts, signals) is treated as an operational error. This has the downside that any change in the format of Lean's diagnostics will require an adapter update. Operational errors aren't cached as completed, so a rollout can be checked again once the backend is fixed. The trace also keeps the status, timing, backend and digests of the specification and submission, so they can be reported separately from wrong answers.

Checking needs Lean 4.23.0 run through the `lean-isolated` wrapper (bubblewrap and per-process limits, Linux only), and if isolation can't be set up it fails closed instead of falling back to the host Lean. This does not represent a complete isolation design for production services, only some per-process limits.

## Where the specifications come from

For the tasks the environment generates itself the specification comes first and the prompt is rendered from it, so there's no open-ended formalisation step (though one should still inspect the renderer and check it). Train and eval splits are de-duplicated and separated by specification digest, which doesn't imply semantic independence or absence from pretraining corpora.

A dataset goes in the other direction, given a question in prose someone has to write the specification, and each question needs its own. Ex: "Weng earns $12 an hour for babysitting. Yesterday, she just did 50 minutes of babysitting. How much did she earn?" becomes `(12*50)//60`, and the specification stored is that expression, not its value. Of the first five [GSM8K](https://github.com/openai/grade-school-math) training questions three were encoded and two were excluded (one gives a number of friends but not how many clips each bought, the other needs a year-to-weeks conversion the question doesn't state). The specifications were written and reviewed by the same model in one context, so the review isn't independent ([details](https://github.com/stanleyngugi/mathcheck-rl/blob/main/docs/GSM8K_DEMONSTRATION.md)).

Note that a specification compiling in Lean only shows that the encoding is well formed, not that it is what it says it is (see [Beyond Compilation](https://arxiv.org/abs/2606.31002) on this gap). It's always possible for whoever writes it to simply forget to encode a certain condition. When reporting results it's good to report specification coverage and fidelity separately from the solve rate.

## Running it with real models

On 23 December MathCheck was [run](https://github.com/stanleyngugi/mathcheck-rl/tree/main/docs/evidence/model-eval-20261223) on 40 generated tasks (10 from each family) with three models through Prime's inference, 4 samples each and no tools. The answers were checked by Lean 4.23.0 in a Prime sandbox. This found a bug in the environment. The published version (Hub 0.1.2) rejected any text around the JSON, but the prompt never said so. Gemma 4 26B got 159 of 160 right and was rewarded for 0, since it shows its working first. It has been fixed, working is now allowed and the prompt says the reply has to end with exactly one `json` block (text after it or a second block is still rejected).

| Model | Rewarded of 160, before | After the fix |
|---|---|---|
| Gemma 4 26B | 0 | 160 |
| Qwen3.5 9B | 29 | 159 |
| Qwen3 30B A3B Instruct (2507) | 0 | 108 |

Qwen3.5 9B went up mostly because the old prompt made it answer with no working (its old answers under the new grader only give 33). What Qwen3 30B still loses is nearly all from leaving out the code fence, which the prompt asks for (159 of its answers were right). In both runs every Lean verdict agreed with a separate Python check of the same answers.

These are single runs and not a benchmark. With the fix the default tasks are close to solved by these models, so there's little left to learn from them, and training would need harder tasks or a weaker model.

## Training

Nothing has been trained on this environment yet, so there is no evidence that optimising this reward improves a model. The one training run in the repo was on an older environment (`native-verify-seq`, where the model writes small Lean functions that are checked against a finite set of stored values). It was 24 GRPO steps with Qwen2.5-1.5B-Instruct and LoRA, and it showed the loop runs end to end. However reward per step was dominated by which task families were in each batch, so it says nothing about learning ([run notes](https://github.com/stanleyngugi/mathcheck-rl/blob/main/docs/RUN_RESULTS.md)). A small pilot for this environment is written up but hasn't been run ([protocol](https://github.com/stanleyngugi/mathcheck-rl/blob/main/docs/M5_PILOT_PROTOCOL.md)).

And yeah, doing RL on maths without using labels is definitely something that others are exploring too. Ex: the recent preprint [JURY-RL](https://arxiv.org/abs/2604.25419) uses rollouts to get answer proposals, and if formal verification of a candidate is not conclusive it falls back to another way of computing a reward. MathCheck's novelty is pretty small and engineering-y, it's just an example of doing things the bounded way by having the environment own the contracts and emit reward verdicts.
