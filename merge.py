# Merge LoRA weights
model = model.merge_and_unload()

# Save 4-bit model
model.save_pretrained("./oliviaai_qlora_4bit")

# Experimental: Quantize to 3-bit (custom script)
from BFM import quantize_tensor

for name, param in model.named_parameters():
    param.data = quantize_tensor(param.data, bits=3)

model.save_pretrained("./oliviaai_qlora_3bit")
