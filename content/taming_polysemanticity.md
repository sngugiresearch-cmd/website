# Training choices and incidental polysemanticity in a toy model

I ran some experiments on toy models to test whether there are factors during a network's training that influence how polysemantic its representations end up being (when probed using SAEs). The network is a small MLP that takes 8 sparse, correlated features, and the hidden layers are slightly larger than the input (12) to ensure that polysemanticity is not due to underparameterisation. It was trained under all 16 combinations of initialisation, noise, regularisation and activation with 10 seeds each, and for every run a sparse autoencoder was trained on its last hidden layer to see how much the SAE's feature directions overlap.

Ex: with random init and bipolar noise the baseline (an L1 weight penalty and ReLU) gets an Interference score (a weighted measure of how much the SAE's directions overlap) of 8.62, and switching to L2 and GELU together brings it down to 6.57. Switching only one of them gives about 7.4 either way (7.47 with L2 and 7.36 with GELU).

Across all 16 it looks like GELU has the biggest and most consistent effect, and L2 a smaller one that is less certain. Init and noise can't be told apart from seed variation. This is all in a toy setting and the measures have some problems of their own (below). The first version of this post only ran 8 of the combinations, with GELU always alongside L2, and it credited L2 for the whole drop. The original code is [on GitHub](https://github.com/stanleyngugi/taming_polysemanticity).

## Motivation

Polysemanticity is a big problem for MI, and a big concern for safety. Historically it has been understood as a consequence of superposition (i.e. if the network is trying to represent more features than it has dimensions to represent them on). But more recently it has been found that polysemanticity can also appear incidentally, even in overcapacity settings, due to a variety of factors during training ([Lecomte et al. 2023](https://arxiv.org/abs/2312.03096)). Some examples of these are regularisation (in particular things that induce winner-take-all dynamics) and noise (which can induce chance correlations between features and neurons).

There have been lots of papers trying to improve the ability of SAEs to decompose features (TopK SAEs, JumpReLU SAEs, Gated SAEs etc.). But if a network is trained in a way that induces a highly polysemantic representation, then even the best SAE might struggle to decompose it.

The factors I looked at were starting with an orthogonal initialisation (to reduce chance correlations between features and neurons) and using L2 regularisation instead of L1 (to reduce winner-take-all effects). I also tried a GELU activation function (to help gradient flow) and adding in noise with positive kurtosis during training (to break up lock-ins between features and neurons).

## Setup

To get a strong signal, I made the data "polysemanticity-tempting". The 8 features are split into three groups ([0, 1, 2], [3, 4] and [5, 6, 7]) and each group is switched on with 60% probability. The features in a group share a common component so they tend to fire together, then each feature is zeroed with 50% probability and clipped at 0. The targets are mostly non-linear functions of the features (products, sin, tanh) and target i is scaled by 0.9<sup>i</sup>. Each seed gets 1024 samples (820 train and 204 validation), the details are in [`utils.py`](https://github.com/stanleyngugi/taming_polysemanticity/blob/main/utils.py).

The network is a 5 layer MLP (8 → 12 → 12 → 12 → 12 → 8) trained with Adam for 2000 full batch steps. The four factors were

- orthogonal init instead of PyTorch's default
- noise from a Student t with 3 degrees of freedom instead of bipolar noise (±0.1 with a random sign), added to the last hidden layer during training at the same standard deviation
- L2 (Adam's weight_decay of 1e-4, which also applies to the biases) instead of L1 (1e-4 × the sum of absolute weights added to the loss)
- GELU instead of ReLU

The same coefficient is used for both penalties but nothing was done to make them comparable in strength.

The SAE is 12 → 16 → 12 with a LeakyReLU, an L1 penalty of 1e-4 on its latents and small positive encoder biases, trained for 1000 steps on the network's last hidden layer. It is the same for every configuration, so when I'm ablating between L1 and L2 regularisation, I'm ablating the regularisation on the network, not the SAE.

MACS is the mean absolute cosine similarity between the SAE's 16 decoder directions, and Interference is the sum of their squared cosine similarities over pairs, with pair (i, j) weighted by `0.9**(i % 8) * 0.9**(j % 8)`. For both, lower is better, as it shows that the SAE features are more disentangled.

## Rerunning it

For this version the experiment was [rerun](https://github.com/stanleyngugi/taming_polysemanticity/blob/main/rerun/RESULTS.md) with all 16 combinations, on a CPU and with one line changed. The SAE sets its encoder weights to a transposed view of the decoder's, so on a CPU the two stay tied through training (which gives much lower scores, eg 4.79 instead of 8.62 for the baseline), and adding `.clone()` unties them. Moving the model to a GPU copies each parameter separately, so the runs behind the first version were most likely untied, but that's inferred and no GPU run was done. The rerun's numbers are close to the ones published before (within the spread across seeds) and they're the ones used below.

## Results

Each row is the effect of changing one factor with the other three held fixed, averaged over the 8 pairs of configurations. It is paired by seed (seed s gives the same data in every configuration), so t has 9 degrees of freedom. Pairs is how many of the 8 went down, and seeds is how many of the 10 went the same way as the mean.

| Change | Interference | t | Pairs | Seeds | MACS |
|---|---|---|---|---|---|
| ReLU to GELU | -0.94 (-11.7%) | -5.8 | 7/8 | 10/10 | -6.8% |
| L1 to L2 | -0.73 (-9.2%) | -2.7 | 7/8 | 7/10 | -5.8% |
| Random to orthogonal | -0.49 (-6.2%) | -1.5 | 6/8 | 7/10 | -3.2% |
| Bipolar to positive kurtosis | +0.33 (+4.4%) | 0.75 | 2/8 | 6/10 | +1.7% |

The four runs from the example are below (random init and bipolar noise, means over 10 seeds, ± is `np.std`).

| Reg | Act | MACS | Interference | Train MSE |
|---|---|---|---|---|
| L1 | ReLU | 0.294 | 8.62 ± 2.3 | 0.0127 |
| L1 | GELU | 0.271 | 7.36 ± 1.2 | 0.0126 |
| L2 | ReLU | 0.270 | 7.47 ± 1.5 | 0.0036 |
| L2 | GELU | 0.255 | 6.57 ± 1.2 | 0.0025 |

GELU lowers Interference in 7 of the 8 pairs and on all 10 seeds, and MACS in all 8 pairs. L2 also lowers both, but it is smaller and less consistent across seeds, and it wouldn't clearly survive correcting for the 8 tests in the table. Each of the two does less when the other is already there (L2 is -0.97 with ReLU and -0.49 with GELU, GELU is -1.18 with L1 and -0.70 with L2), though those splits only have 4 pairs each. Orthogonal init and the positive kurtosis noise can't be told apart from seed variation.

My proposed explanation was that L1 can encourage winner-take-all dynamics, while L2 can encourage a more distributed representation. L2 does lower both measures here, but nothing in these runs tests the mechanism, so it is still a hypothesis.

## Problems with the measures

- The weights in Interference are indexed by SAE latent, and latent i has nothing to do with input feature i, so the weighting is arbitrary.
- Calibrated MACS was broken (permuting the decoder columns doesn't change the pairwise cosines) and has been dropped.
- L0 and the SAE's reconstruction error are computed on normalised activations but the SAE is trained on raw ones, so those are left out too.
- Nothing checks whether the SAE latents line up with the 8 known input features.

Apart from that this is obviously a toy model. The data is synthetic and I specifically designed it to have correlated features. I also use a vanilla SAE architecture (LeakyReLU) rather than TopK ([Gao et al. 2024](https://arxiv.org/abs/2406.04093)), JumpReLU or Gated ([Rajamanoharan et al. 2024](https://arxiv.org/abs/2404.16014)) ones. It's unclear if this applies to LLMs, I haven't tried it there and it may or may not.

## What's still missing

A sweep over the coefficient for L1 and for L2 hasn't been done, so the L2 result is for one setting of each. Also the SAE latents haven't been compared with the true input features directly, which the toy setup would allow.

## References

Gao, L., la Tour, T. D., Tillman, H., Goh, G., Troll, R., Radford, A., Sutskever, I., Leike, J., & Wu, J. (2024). Scaling and evaluating sparse autoencoders. arXiv preprint arXiv:2406.04093.

Lecomte, V., Thaman, K., Schaeffer, R., Bashkansky, N., Chow, T., & Koyejo, S. (2023). What Causes Polysemanticity? An Alternative Origin Story of Mixed Selectivity from Incidental Causes. arXiv preprint arXiv:2312.03096.

Rajamanoharan, S., Conmy, A., Smith, L., Lieberum, T., Varma, V., Kramár, J., Shah, R., & Nanda, N. (2024). Improving Dictionary Learning with Gated Sparse Autoencoders. arXiv preprint arXiv:2404.16014.
