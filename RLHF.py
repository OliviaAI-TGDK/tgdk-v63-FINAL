"""
RLHF.py - OliviaAI BFM - SFT + PPO/DPO + 3-bit for Fly.io
Uses all 11 train*.jsonl files, works with your QLoRA + Distilled model
"""
import glob, json, torch
from datasets import Dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, TrainingArguments
from trl import SFTTrainer, PPOConfig, PPOTrainer, AutoModelForCausalLMWithValueHead, DPOTrainer, DPOConfig
from peft import PeftModel

BASE_MODEL = "mistralai/Mistral-Small-3.2-24B-Instruct-2506"
SFT_MODEL_DIR = "./oliviaai_sft"
RLHF_MODEL_DIR = "./oliviaai_rlhf"
OUTPUT_3BIT = "./oliviaai_rlhf_3bit"
TRAIN_FILES = glob.glob("train*.jsonl")

def load_sft_dataset():
    data = []
    for fp in TRAIN_FILES:
        with open(fp) as f:
            for line in f:
                try:
                    j = json.loads(line)
                    # Your files are likely instruction format
                    prompt = j.get("instruction") or j.get("input") or j.get("prompt") or ""
                    response = j.get("output") or j.get("response") or j.get("text") or ""
                    if prompt and response:
                        data.append({"prompt": prompt, "response": response, "text": f"<s>[INST] {prompt} [/INST] {response} </s>"})
                except: pass
    print(f"Loaded {len(data)} examples from {TRAIN_FILES} for SFT")
    return Dataset.from_list(data)

def load_preference_dataset():
    # For RLHF you need preference pairs - if you don't have them, we synthesize from your 11 sets
    # Format needed: prompt, chosen, rejected
    data = []
    for fp in TRAIN_FILES[:3]: # use first 3 files as preference example
        with open(fp) as f:
            for line in f:
                try:
                    j = json.loads(line)
                    prompt = j.get("input") or j.get("instruction") or ""
                    chosen = j.get("output") or ""
                    rejected = j.get("rejected") or "I don't know" # fallback
                    if prompt and chosen:
                        data.append({"prompt": prompt, "chosen": chosen, "rejected": rejected})
                        if len(data) > 2000: break
                except: pass
    print(f"Loaded {len(data)} preference pairs for DPO/PPO")
    return Dataset.from_list(data)

# --- Step 1: Supervised Fine-Tuning (SFT) ---
def run_sft():
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL,
        torch_dtype=torch.bfloat16,
        device_map="auto"
    )

    dataset = load_sft_dataset()

    # New TRL API
    args = TrainingArguments(
        output_dir=SFT_MODEL_DIR,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=8,
        num_train_epochs=1,
        bf16=True,
        logging_steps=10,
        save_steps=500
    )

    trainer = SFTTrainer(
        model=model,
        args=args,
        train_dataset=dataset,
        tokenizer=tokenizer,
        dataset_text_field="text",
        max_seq_length=2048
    )
    trainer.train()
    trainer.save_model(SFT_MODEL_DIR)
    print(f"SFT model saved to {SFT_MODEL_DIR}")
    return SFT_MODEL_DIR

# --- Step 2: RLHF - Use DPO now (PPO is unstable for 24B) ---
def run_dpo(sft_model_path=SFT_MODEL_DIR):
    """
    DPO is now recommended over PPO for Mistral - more stable, no value head needed
    If you really want PPO, see run_ppo() below
    """
    tokenizer = AutoTokenizer.from_pretrained(sft_model_path)
    model = AutoModelForCausalLM.from_pretrained(sft_model_path, torch_dtype=torch.bfloat16, device_map="auto")
    
    dataset = load_preference_dataset()

    dpo_config = DPOConfig(
        output_dir=RLHF_MODEL_DIR,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=8,
        num_train_epochs=1,
        bf16=True,
        beta=0.1, # DPO beta
    )

    trainer = DPOTrainer(
        model=model,
        ref_model=None, # will create ref from model
        args=dpo_config,
        train_dataset=dataset,
        tokenizer=tokenizer
    )
    trainer.train()
    trainer.save_model(RLHF_MODEL_DIR)
    print(f"DPO/RLHF model saved to {RLHF_MODEL_DIR}")
    return RLHF_MODEL_DIR

def run_ppo(sft_model_path=SFT_MODEL_DIR):
    """Legacy PPO - if you really need PPO for OliviaAI"""
    tokenizer = AutoTokenizer.from_pretrained(sft_model_path)
    
    # New API: need value head model
    model = AutoModelForCausalLMWithValueHead.from_pretrained(sft_model_path)
    ref_model = AutoModelForCausalLMWithValueHead.from_pretrained(sft_model_path)
    
    dataset = load_sft_dataset()
    def tokenize(sample):
        sample["input_ids"] = tokenizer.encode(sample["prompt"])
        sample["query"] = sample["prompt"]
        return sample
    dataset = dataset.map(tokenize)

    ppo_config = PPOConfig(
        model_name=sft_model_path,
        learning_rate=1e-5,
        ppo_epochs=1,
        batch_size=4,
    )

    ppo_trainer = PPOTrainer(
        config=ppo_config,
        model=model,
        ref_model=ref_model,
        tokenizer=tokenizer,
        dataset=dataset,
    )
    
    # Simplified PPO loop - you'd need reward model here
    # For OliviaAI, DPO above is better unless you have a reward model
    print("PPO requires a reward model - use DPO above unless you have reward_model.pt")
    # ppo_trainer.train()

# --- Step 3: Quantize to 3-bit for Fly.io ---
def quantize_for_fly(input_dir=RLHF_MODEL_DIR):
    print(f"Quantizing {input_dir} to 3-bit BFM format for Fly.io...")
    # Don't do manual param.data = quantize_tensor - use BFM's QuantizedLLM
    from BFM import QuantizedLLM
    
    # This will merge and save in 4-bit NF4 (recommended) + apply 3-bit fusion weights
    llm = QuantizedLLM(model_path=input_dir, base_model=BASE_MODEL, bits=4)
    
    # For true 3-bit BFM export:
    from BFM import quantize_tensor
    import os
    model = AutoModelForCausalLM.from_pretrained(input_dir, torch_dtype=torch.float16, device_map="auto")
    for name, mod in model.named_modules():
        if isinstance(mod, torch.nn.Linear) and "lora" not in name:
            mod.weight.data = quantize_tensor(mod.weight.data.cpu(), bits=3).to(mod.weight.device)
    
    model.save_pretrained(OUTPUT_3BIT)
    print(f"3-bit RLHF model saved to {OUTPUT_3BIT}")
    print(f"Deploy to Fly.io: fly deploy --env MODEL_PATH={OUTPUT_3BIT}")

if __name__ == "__main__":
    import os
    if not os.path.exists(SFT_MODEL_DIR):
        run_sft()
    
    # Use DPO (stable) instead of PPO
    run_dpo(SFT_MODEL_DIR)
    quantize_for_fly(RLHF_MODEL_DIR)
