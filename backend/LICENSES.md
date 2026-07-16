# Model licenses

The The TRanslateProject application code and the model weights are separate works. Review the upstream license text and model card before every deployment.

| Component | Upstream model | License | Operational consequence |
|---|---|---|---|
| English ASR | `nvidia/parakeet-unified-en-0.6b` | NVIDIA Open Model License | Use is subject to NVIDIA's model terms. |
| Yorùbá ASR | `ogunlao/SBPN_multilingual_base` | CC BY-NC-SA 4.0 | Attribution, non-commercial, and share-alike restrictions apply. |
| Translation | `AfriNLP/AfriNLLB-12enc-6dec-iterative-514m-ft` | CC BY-NC 4.0 | Attribution and non-commercial restrictions apply. |
| Tokenizer fallback | `facebook/nllb-200-distilled-600M` SentencePiece asset | See upstream repository | Confirm its terms alongside AfriNLLB before redistribution. |

The selected stack is intended for research, prototype, and other non-commercial evaluation. It is **not a commercially cleared model stack**. Commercial deployment requires separate permission from the relevant rights holders or replacement models whose licenses permit the intended use. This document is an engineering inventory, not legal advice.
