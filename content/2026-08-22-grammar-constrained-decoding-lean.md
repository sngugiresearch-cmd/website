# What a Grammar Does to AI-Generated Lean Proof Steps

Lean is a language and tool for writing proofs that a computer can check, and the commands that make steps in a proof are called tactics (eg `rw [mul_comm]` or `exact f x`). I built a small grammar for these steps from Mathlib (Lean's maths library) and used it to constrain Qwen2.5-Coder-7B-Instruct while it generates (I use vLLM and llguidance to do the sampling). When we constrain to the grammar, 640/640 of the outputs (after "cleaning") have first lines accepted by the grammar I use to score the outputs. Without the grammar, I get 420/640 on the same prompts.

Accepted only means the scoring grammar takes the line. It doesn't mean Lean would parse it, or that the step is correct. The grammar is also quite permissive. For example, it will accept `rw [` with the bracket never closed, or just saying `sorry` (because sorry is an identifier), and it will even accept various English sentences, as long as they start with an identifier. This is an experiment about how the model's output distribution changes, it doesn't involve running anything in Lean or training any models.

## The grammar

A lot of proof steps start with a familiar word (`rw`, `simp`, `exact`, `apply`, `intro`), and if a model keeps using those actions, perhaps a compact grammar can guide its generation without representing the whole of Lean. Initially, for me, the approach to defining this grammar was a bit hacky, and mostly looked for keywords. Mostly, the arguments to keywords weren't specifically limited. However often there was a common form, and it was coded as an alternative. This is a shortened version of the [actual file](https://github.com/stanleyngugi/ai-proof-grammars/blob/main/post2-constrained-decoding/grammar_report.py) (which has 53 named alternatives plus a generic fallback)

```lark
start: tactic

tactic: rw_tac
      | exact_tac
      | rfl_tac
      | generic_tac

rw_tac.2: "rw"i ARGS
exact_tac.2: "exact"i ARGS
rfl_tac.2: "rfl"i

generic_tac.-1: IDENT ARGS?
IDENT: /[A-Za-z_][A-Za-z0-9_'!]*/
ARGS: /.+/

%import common.WS
%ignore WS
```

Notice that `rw_tac` expects to see a literal "rw" followed by some arguments, but those arguments are not expected to be a list. `ARGS` simply matches an arbitrary string, so nothing checks that a closing bracket matches an opening one. The line `rfl nonsense` would not match `rfl_tac`, but it would match `generic_tac` (the `.2` and `.-1` priorities only decide which rule is used if both can match). These aren't hypotheticals, `rw [`, `exact (`, `sorry`, `rfl nonsense` and "The first step is to induct on the structure of n." are all accepted by the [companion code](https://github.com/stanleyngugi/ai-proof-grammars) and checked in its tests.

When I first ran it on Mathlib it accepted 99.86% of 144,154 extracted entries, and the top 20 leading keywords covered 84.9% of them. However while auditing the code recently, I found a way in which the historical extractor was merging too much. It was merging together lines that started with more indentation before it had determined where the individual proof steps were, so this proof

```lean
example (p q : Prop) (h : p ∧ q) : q ∧ p := by
  constructor
  · exact h.2
  · exact h.1
```

comes out as the single entry `constructor · exact h.2 · exact h.1`. While this contains some of the right words, it doesn't contain the right structure, and isn't the right thing to be counting. (It does parse, using the generic argument slot in the grammar, so it wouldn't have been found by auditing parse failures.) The original corpus checkout also isn't in the repo, so both numbers are historical and can't be rerun exactly.

## How much it rejects

To get a sense for what the grammar rejects, I took 5,000 entries from a later Mathlib checkout (commit `53c82c1`, same extractor) and gave each one a random mutation. Only 9 of the 5,000 untouched entries were rejected. Of the 4,783 that actually changed (some mutations leave a line as it was), only 219 were rejected (4.6%), and 217 of those come from shuffling the whole line.

<figure>
<img src="/assets/cfg/mutation-rejection.svg" width="820" height="480" alt="Full token shuffle rejects 217 of 741 examples; truncation and argument shuffle reject one each; the remaining four classes reject zero." loading="lazy">
<figcaption>Rejection depends strongly on the mutation class. Counts and the historical extraction procedure are part of the result.</figcaption>
</figure>

Shuffling the entire string can move punctuation into the leading position. Replacing a keyword with an English word leaves the broad identifier-led shape intact, so none of those were rejected. The prose bar in the figure (0 of 1,630 rejected) is close to guaranteed by how it was built. Those lines were harvested from saved outputs of the second model below, partly from runs that already used the grammar, and only lines starting with a letter were kept. The most we can say about the grammar is that it accepts some relatively broad set of identifier-led surface forms with a bit of structure on top.

## Masking tokens while sampling

When we sample from a language model, at each step we compute a distribution over the next token, and the grammar modifies this distribution to change what we sample. A token `v` is only allowed if, after decoding it to characters, the prefix generated so far can still be completed to a string in the grammar. If the tokens sampled so far are `x`, then instead of sampling from <i>p</i>(<i>v</i> ∣ <i>x</i>) the distribution is modified to

<div class="equation" role="math" aria-label="q of v given x equals p of v given x times M sub G of x v, divided by the sum over u of p of u given x times M sub G of x u">
<i>q</i>(<i>v</i> ∣ <i>x</i>) = <span class="fraction"><span class="numerator"><i>p</i>(<i>v</i> ∣ <i>x</i>) <i>M</i><sub>G</sub>(<i>x</i>, <i>v</i>)</span><span class="denominator">∑<sub>u</sub> <i>p</i>(<i>u</i> ∣ <i>x</i>) <i>M</i><sub>G</sub>(<i>x</i>, <i>u</i>)</span></span>
</div>

where <i>M</i><sub>G</sub>(<i>x</i>, <i>v</i>) ∈ {0, 1} is a mask indicating whether or not `v` is a valid continuation of `x`. Intuitively, the sampling distribution is set to 0 for invalid choices, and renormalised (eg two allowed tokens at 0.5 and 0.2 become 0.714 and 0.286 if the other 0.3 is masked out). This changes the sampling distribution even if the underlying model weights are unchanged, and since future tokens are conditioned on the changed distribution, it changes future probabilities too.

It's easier to see with a much stricter rewrite grammar.

```lark
start: "rw" "[" name ("," name)* "]"
name: /[A-Za-z_][A-Za-z0-9_'.]*/
%import common.WS
%ignore WS
```

Given the partial generation `rw [`, it's valid to start generating an identifier. Given `rw [mul_`, it's still valid to continue generating the identifier. Once the generation is `rw [mul_comm`, it's valid to generate a closing bracket to complete it, or a comma to start another element of the list. Crucially though, it's not valid to stop generation at this point! The model isn't generating terminals of this grammar but tokens from its vocabulary (one token can hold the end of a name and a bracket), so it's wrong to check just the first character of the token.

Generation can also be stopped by something else (eg running out of tokens) at a point where the output is still a valid prefix but not a complete string in the grammar. Unfortunately, the original files don't contain this information, so for now, we can't tell from them whether generation stopped because it was complete, or measure the number of tokens used for the completion.

## The Qwen run

The task was to generate a single first tactic, given the statement of a theorem. Each of 80 statements sampled from Mathlib was put in a Lean code block followed by `by`, with a request for exactly one tactic line that would be a reasonable first step ([full driver](https://github.com/stanleyngugi/ai-proof-grammars/blob/main/post2-constrained-decoding/gen_eval.py)). There were 8 samples per statement (one request each, `n=1`) at temperature 0.8, top-p 0.95 and at most 64 output tokens. This ran on vLLM 0.10.2 with the guidance backend, and the unconstrained run is the same request without the grammar.

The [generation grammar](https://github.com/stanleyngugi/ai-proof-grammars/blob/main/post2-constrained-decoding/grammar_lean.lark) was adapted from the scoring grammar to work with the guidance backend, and isn't (as far as I'm aware) provably equivalent to it. However the two grammars share what to me seem like the most important features, they both allow very arbitrary arguments and both have a fallback of just allowing any identifier. The scorer does some cleanup (it strips an outer markdown code fence and takes the first non-empty line) and the same cleanup is used for both conditions.

| First cleaned line, 640 samples each | Unconstrained | Constrained |
|---|---:|---:|
| Named alternative | 388 | 592 |
| Generic fallback | 32 | 48 |
| Rejected by the scoring grammar | 220 | 0 |
| Leading keyword in the Mathlib keyword table | 385 | 584 |
| At least one identifier flag | 319 | 339 |
| Mentions `sorry` or `admit` | 2 | 16 |
| Distinct strings per statement (out of 8) | 7.10 | 7.00 |

<figure>
<img src="/assets/cfg/qwen-acceptance.svg" width="820" height="410" alt="Of 640 Qwen samples in each condition, the unconstrained run has 388 named matches, 32 generic matches, and 220 rejections; the constrained run has 592 named matches, 48 generic matches, and no rejections." loading="lazy">
<figcaption>Classification of first cleaned lines. These are CFG outcomes, not Lean execution outcomes.</figcaption>
</figure>

This is an improvement of 34.375 percentage points, or 220 more accepted strings on the fixed budget that was used, and more of the outputs start with a keyword from the Mathlib table. Even though the grammar is permissive, it still rules out some things, and so it still changes the distribution of outputs. Ex: one unconstrained sample (goal 29184, sample 1) is `` `apply comp_idem` `` with single backticks, which the scoring grammar rejects since the cleaner only strips triple backticks. Removing them would change the score, though it wouldn't tell us whether `comp_idem` is even a real name.

`sorry` and `admit` went from 2 to 16, and the grammar can't stop that, since `sorry` gets in through the generic identifier. Even without that, `exact sorry` would get in through the unrestricted argument. One unconstrained sample is `have hB_cont := continuous_comp (continuous_id ∘ f) hg.continuous; sorry`, which the grammar accepts as a `have` while the lexical check flags the sorry (both are correct, the two scorers are looking for different things). The identifier flags barely moved, which makes sense because the grammar does not constrain most of the argument slots. (The checker isn't a perfect oracle for hallucination either, since names are looked up by their short name.) Distinct strings per statement stayed about the same, though `simp [h1]` and `simp [h2]` count as different strings even if they have the same effect.

Mean request latency was about 14% higher with the grammar (0.347 s vs 0.304 s), but the median is 0.23 s in both, so that's a difference in the mean only.

To check how much the named alternatives were doing I removed them, keeping only the generic rule, focus bullets and case arms, and ran both grammars on the first cleaned line of all 1,280 saved Qwen outputs. Both give 420/640 unconstrained and 640/640 constrained, with no disagreement on any line. This is not a proof that the two grammars accept the same language, but the only functional difference between them, as far as I can tell, is in the names of the alternatives. This goes some way to explaining the disconnect between the large percentage of named matches and the low percentage of rejections, I think.

The prompts have problems of their own. The 80 statements came from a heuristic text extraction and some of them are missing context, for instance the saved prompt for `card_pow_le` contains two branches of a proof as well as the next theorem declaration. Furthermore, the task is not the same as predicting the next tactic in a proof, since the model is not given the current state of the proof.

## A second model

There are also saved first-step runs from [Goedel-Prover-V2-8B](https://arxiv.org/abs/2508.03613) on the same 80 statements. Unconstrained, every one of its 640 outputs starts with a markdown heading (eg `### Understanding the Problem`), so 0/640 first lines are accepted. Constrained, 541/640 are accepted, but 503 of those only through the generic fallback, and the outputs look like this (all from the first statement in the file)

```text
xx := 1234567890000000000000000000000000000000000000000000000000000
earnings per share (EPS). The current share price is $16, and there are 10,000,000 shares outstanding. ...
old and new are two different variables, so this is not a counterexample. ...
```

Each of these starts with an identifier, so it's in the language of a grammar with a generic rule and arbitrary arguments. That also makes it hard to tell whether the constraint was applied properly in this run, and I'm not sure that the setup was constrained correctly. One could create a tiny grammar which only allows the word `rfl`, and then show that the server returns a generation with `simp`. However if the grammar allows arbitrary text starting with an identifier, then it's harder to show that an English sentence generated by the model shouldn't have been generated.

The original proposal for this project allowed informal reasoning before switching on the grammar, but the runs here all ask for a tactic directly.

## What doesn't work yet

This experiment doesn't directly measure whether the resulting strings are accepted by the Lean parser, or whether the tactics complete successfully, or whether the proofs complete, or how many tokens it saves, or how well it trains. The main supported result is a big increase in first-line acceptance by a permissive grammar for one 7B model, on 640 samples per condition. Some of the things to try next are to extend the supported grammars, to extend the diagnostics for how often the enforcement is helping, to make the inputs to the experiment more faithful, and to compare the interfaces for the output in a controlled way. (One idea from the original project for that last one, not tried yet, is wrapping tactics in Lean macros with a few fixed argument slots that a grammar can model.)

## Reproducing it

All the inputs and analyses are in the [companion repo](https://github.com/stanleyngugi/ai-proof-grammars), and the checks here don't need a GPU or Lean.

```bash
pip install -r requirements-analysis.txt
python analysis/audit.py
python -m unittest discover -s tests
```

The counts above are in `analysis/audit.json` (and `analysis/strength.json` for the mutation run), and the [evidence map](https://github.com/stanleyngugi/ai-proof-grammars/blob/main/docs/evidence.md) says where each number comes from and which ones are historical.

*This used to be two articles, the originals from 22 August 2026 are archived [here](https://stanleyngugi.netlify.app/archive/revisions/2026-08-22-lean-tactic-language-cfg-original) and [here](https://stanleyngugi.netlify.app/archive/revisions/2026-08-22-grammar-constrained-decoding-lean-original).*

## References

<div class="refs">
<p>Hui, B., et al. (2024). <a href="https://arxiv.org/abs/2409.12186">Qwen2.5-Coder Technical Report</a>. arXiv:2409.12186.</p>
<p>Lin, Y., et al. (2025). <a href="https://arxiv.org/abs/2508.03613">Goedel-Prover-V2: Scaling Formal Theorem Proving with Scaffolded Data Synthesis and Self-Correction</a>. arXiv:2508.03613.</p>
<p>Guidance contributors. <a href="https://github.com/guidance-ai/llguidance">llguidance</a>. Tokenizer-aware grammar constraints and structured generation.</p>
<p>Kwon, W., et al. (2023). <a href="https://arxiv.org/abs/2309.06180">Efficient Memory Management for Large Language Model Serving with PagedAttention</a>. SOSP 2023. The vLLM serving system.</p>
<p>Lean community. <a href="https://github.com/leanprover-community/mathlib4">Mathlib</a>. The Lean 4 mathematical library. The dated mutation rerun uses revision 53c82c1c23ec418ebf7290390bc8108957bef853.</p>
</div>
