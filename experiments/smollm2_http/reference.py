"""Independent full-prefix generation using the Transformers generation API."""
import json
import torch
from backend import tok, model, PIN
from workload import PROMPTS, STEPS

def create():
    result = []
    with torch.inference_mode():
        for prompt in PROMPTS:
            ids = tok.encode(prompt, add_special_tokens=False, return_tensors="pt")
            out = model.generate(input_ids=ids, attention_mask=torch.ones_like(ids),
                do_sample=False, use_cache=False, num_beams=1, max_new_tokens=STEPS,
                pad_token_id=tok.eos_token_id)[0,ids.shape[1]:].tolist()
            result.append(dict(prompt=prompt, input_ids=ids[0].tolist(), output_ids=out,
                text=tok.decode(out, skip_special_tokens=True, clean_up_tokenization_spaces=False),
                reason="stop" if out[-1]==tok.eos_token_id else "length"))
    print(json.dumps({"pin":PIN,"workloads":result},indent=2))

if __name__=="__main__":
    create()
