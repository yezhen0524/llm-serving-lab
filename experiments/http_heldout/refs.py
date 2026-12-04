"""Generate held-out greedy references by recomputing the full prefix."""
from pathlib import Path
import json
import torch

from backend import tok, model, PIN

design = json.loads(Path(__file__).with_name("design.json").read_text())
cases = []
with torch.inference_mode():
    for prompt in design["prompts"]:
        ids = tok.encode(prompt, add_special_tokens=False, return_tensors="pt")
        generated = model.generate(input_ids=ids, attention_mask=torch.ones_like(ids),
            do_sample=False, use_cache=False, num_beams=1, max_new_tokens=design["max_new_tokens"],
            pad_token_id=tok.eos_token_id)[0, ids.shape[1]:].tolist()
        cases.append(dict(prompt=prompt, input_ids=ids[0].tolist(), output_ids=generated,
            text=tok.decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=False),
            reason="stop" if generated[-1] == tok.eos_token_id else "length"))
print(json.dumps({"pin":PIN, "workloads":cases}))
