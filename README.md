# OliviaAI BFM - Binary Fusion Model with Duoquadratal Pipeline
Copyright (c) TGDK 2026 - All Rights Reserved

**Hostable on Fly.io | Trained on 11 datasets | Distilled from Mistral Large 3 675B**

OliviaAI BFM is a 3/4-bit quantized RAG + fusion architecture with voice system (Keldra) integration.

## Architecture

```
[11 train*.jsonl] -> QLoRA Fine-Tune (Mistral Small 24B) 
                  -> Distill from Mistral Large 3 675B (Teacher)
                  -> NAS search for best width/depth/bits
                  -> RLHF (DPO) 
                  -> Merge LoRA
                  -> BFM Quantization (4-bit LLM + 3-bit Fusion Layer)
                  -> Fly.io L40S Deployment
```

Components:
- **QuantizedEmbeddingModel**: `intfloat/e5-mistral-7b-instruct` in 4-bit, builds FAISS from all 11 sets
- **BinaryFusionLayer**: Custom `-3..3` 3-bit quantization (BFM core) - fuses query + retrieved embeddings
- **QuantizedLLM**: Mistral Small 24B QLoRA merged, loaded as 4-bit NF4 (13GB VRAM)
- **MemoryChain**: Keldra voice system integration
- **DuoquadratalPipeline**: 4-quad fusion RAG pipeline

## Training Sets (11 files)

```
train.jsonl
train1.jsonl - train10.jsonl
trainex.jsonl
```

All loaded via `glob("train*.jsonl")`.

## Quick Start

### 1. QLoRA Fine-Tune
```bash
python QLoRA.py
# Output: ./oliviaai_qlora_4bit
```

### 2. Distill from Large 3 675B
```bash
python destill.py
```

### 3. NAS Search for Fly.io
```bash
python NAS.py
# Best for L40S: w=0.75, d=0.75, bits=4 (10.1GB VRAM)
```

### 4. RLHF
```bash
python RLHF.py
```

### 5. Merge + Quantize
```bash
python merge.py
```

### 6. Test BFM
```bash
python BFM.py --serve --port 8080
```

## Fly.io Deployment - YES, Hostable

Mistral Small 24B 4-bit = 13GB VRAM + Embed 2GB + FAISS 3GB = 18GB < L40S 48GB

```bash
fly volume create oliviaai_data --region iad --size 100
fly secrets set MISTRAL_API_KEY=xxx HF_TOKEN=xxx
fly deploy --ha=false
fly logs
```

## Models

- Base: `mistralai/Mistral-Small-3.2-24B-Instruct-2506`
- Teacher: `mistralai/Mistral-Large-3-675B-Instruct-2512` (675B MoE)
- Embedding: `intfloat/e5-mistral-7b-instruct`

## BFM Quantization

- LLM: 4-bit NF4 via bitsandbytes (hardware accelerated)
- Fusion Layer: 3-bit custom -3..3 via quantize_tensor()
- No load_in_3bit in bitsandbytes - use GPTQ/AWQ for true 3-bit or custom Triton kernel

## Legal

Copyright (c) TGDK 2026. All Rights Reserved.

This project, including OliviaAI BFM architecture, BinaryFusionLayer, DuoquadratalPipeline, and all associated code, models, and training data (11 train sets), is proprietary to TGDK.

No part of this software may be reproduced, distributed, or transmitted in any form or by any means without prior written permission from TGDK.

Unauthorized copying, modification, or distribution is strictly prohibited.

## Contact

TGDK - 2026
