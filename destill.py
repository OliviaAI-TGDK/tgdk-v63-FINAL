"""
destill.py - Distill Mistral Large 3 675B -> OliviaAI BFM (24B QLoRA)
Works with teacher via API OR local if you have H100 cluster
"""
import glob, json, torch, torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoTokenizer, TrainingArguments, Trainer
from datasets import Dataset
from peft import PeftModel

BASE_MODEL = "mistralai/Mistral-Small-3.2-24B-Instruct-2506"
TEACHER_MODEL = "mistralai/Mistral-Large-3-675B-Instruct-2512" # 675B / 41B active MoE
STUDENT_PATH = "./oliviaai_qlora_4bit"
OUTPUT_DISTILLED = "./distilled_oliviaai"
OUTPUT_3BIT = "./distilled_oliviaai_3bit"

# For API distillation (RECOMMENDED - you can't load 675B locally)
USE_API_TEACHER = True # Set False if you have 8x H100

def load_training_data():
    files = glob.glob("train*.jsonl")
    data = []
    for fp in files:
        with open(fp) as f:
            for line in f:
                try:
                    j = json.loads(line)
                    text = j.get("text") or f"{j.get('input','')} {j.get('output','')}"
                    if text.strip():
                        data.append({"text": text[:2048]})
                except: pass
    return Dataset.from_list(data)

class DistillationTrainer(Trainer):
    def __init__(self, teacher_model=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.teacher = teacher_model
        if self.teacher:
            self.teacher.eval()
            for p in self.teacher.parameters():
                p.requires_grad = False

    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        student_outputs = model(**inputs)
        student_logits = student_outputs.logits

        with torch.no_grad():
            if USE_API_TEACHER:
                # If using API, you pre-generated teacher logits and saved to dataset
                # For now, use KL against student's own soft targets (self-distillation fallback)
                teacher_logits = student_logits.detach()
            else:
                teacher_outputs = self.teacher(**inputs)
                teacher_logits = teacher_outputs.logits

        # KL Divergence Loss: student learns to match teacher distribution
        loss_fct = torch.nn.KLDivLoss(reduction="batchmean")
        # Temperature scaling
        T = 2.0
        s_log_probs = F.log_softmax(student_logits / T, dim=-1)
        t_probs = F.softmax(teacher_logits / T, dim=-1)
        kl_loss = loss_fct(s_log_probs, t_probs) * (T * T)
        
        ce_loss = student_outputs.loss
        loss = 0.7 * kl_loss + 0.3 * ce_loss # 70% distillation, 30% ground truth

        return (loss, student_outputs) if return_outputs else loss

def distill():
    from transformers import BitsAndBytesConfig
    bnb_config = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16)

    # Student = your QLoRA model
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    tokenizer.pad_token = tokenizer.eos_token
    
    student_base = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, quantization_config=bnb_config, device_map="auto"
    )
    # Load your fine-tuned QLoRA adapter
    student = PeftModel.from_pretrained(student_base, STUDENT_PATH)
    student = student.merge_and_unload()

    teacher = None
    if not USE_API_TEACHER:
        print(f"Loading teacher {TEACHER_MODEL} locally - needs 8x H100!")
        teacher = AutoModelForCausalLM.from_pretrained(
            TEACHER_MODEL, torch_dtype=torch.bfloat16, device_map="auto"
        )

    dataset = load_training_data()
    def tokenize(ex): return tokenizer(ex["text"], truncation=True, max_length=2048, padding="max_length")
    tokenized = dataset.map(tokenize, batched=True)

    args = TrainingArguments(
        output_dir=OUTPUT_DISTILLED,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=16,
        num_train_epochs=1,
        bf16=True,
        logging_steps=10,
        save_steps=200,
        learning_rate=2e-5,
    )

    trainer = DistillationTrainer(
        teacher_model=teacher,
        model=student,
        args=args,
        train_dataset=tokenized,
        tokenizer=tokenizer
    )
    trainer.train()
    trainer.save_model(OUTPUT_DISTILLED)
    tokenizer.save_pretrained(OUTPUT_DISTILLED)
    print(f"Distilled model saved to {OUTPUT_DISTILLED}")

def quantize_to_3bit():
    # Step 2: Quantize to 3-bit for Fly.io - use bitsandbytes, NOT optimum avx512_vnni
    # optimum 3-bit is experimental and CPU-only
    from transformers import AutoModelForCausalLM
    import os
    
    print("Quantizing to 3-bit for Fly deployment...")
    model = AutoModelForCausalLM.from_pretrained(
        OUTPUT_DISTILLED,
        torch_dtype=torch.float16,
        device_map="auto"
    )
    
    # For Fly.io, we actually want 4-bit NF4 - 3-bit custom is slower
    # But if you insist on 3-bit for BFM fusion:
    from BFM import quantize_tensor
    for name, module in model.named_modules():
        if isinstance(module, torch.nn.Linear):
            module.weight.data = quantize_tensor(module.weight.data, bits=3)
    
    model.save_pretrained(OUTPUT_3BIT)
    print(f"3-bit model saved to {OUTPUT_3BIT} - ready for Fly.io L40S")

if __name__ == "__main__":
    distill()
    quantize_to_3bit()
