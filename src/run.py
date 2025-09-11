import argparse, os, time, json
import pandas as pd
from dotenv import load_dotenv
from tenacity import retry, stop_after_attempt, wait_exponential
from openai import OpenAI
import wandb

load_dotenv()

def load_manifest():
    with open("prompts/manifest.json","r",encoding="utf-8") as f:
        return json.load(f)

def resolve_prompt(ref: str):
    m = load_manifest()
    if ref == "active": ref = m["active"]
    pid, ver = ref.split("@")
    item = next(x for x in m["items"] if x["id"]==pid and x["version"]==int(ver))
    with open(item["path"], "r", encoding="utf-8") as f:
        content = f.read()
    return {"id": pid, "version": int(ver), "sha": item.get("sha",""), "content": content}

def ensure_client():
    key = os.getenv("OPENAI_API_KEY")
    if not key: raise RuntimeError("OPENAI_API_KEY 미설정 (.env를 채우세요)")
    return OpenAI(api_key=key)

@retry(wait=wait_exponential(multiplier=1, min=1, max=20), stop=stop_after_attempt(6))
def ask(client, model, system, user, temperature, top_p, max_tokens):
    r = client.chat.completions.create(
        model=model,
        messages=[{"role":"system","content":system},{"role":"user","content":user}],
        temperature=temperature, top_p=top_p, max_tokens=max_tokens
    )
    return (r.choices[0].message.content or "").strip()

def normalize(s, mode):
    if s is None: return ""
    s = str(s)
    if mode=="exact": return s
    if mode=="strip": return " ".join(s.strip().split())
    if mode=="casefold": return " ".join(s.strip().split()).casefold()
    if mode=="alnum":
        import re
        return "".join(re.findall(r"[0-9A-Za-zㄱ-힣]+", s)).casefold()
    return s

def to01(x, mode):
    s = normalize(x, mode)
    return 1 if s == "1" else 0

def init_wandb(args, prompt, total_rows):
    project = os.getenv("WANDB_PROJECT","dacon-llm-starter")
    entity = os.getenv("WANDB_ENTITY", None)
    mode = "online"
    if not os.getenv("WANDB_API_KEY"):
        mode = "disabled"
    run = wandb.init(
        project=project, entity=entity, mode=mode,
        config={
            "model": args.model, "temperature": 0.4, "top_p": args.top_p,
            "max_tokens": args.max_tokens, "match_mode": args.match_mode,
            "prompt_id": prompt["id"], "prompt_version": prompt["version"], "prompt_sha": prompt["sha"],
            "input_file": os.path.basename(args.input_file), "sheet_name": args.sheet_name or "<default>",
            "input_col": "<auto_user_prompt>", "label_col": args.label_col, "rows": total_rows
        }
    )
    if run and mode!="disabled":
        wandb.run.log_code(".")
    return run

def _normalize_sheet_arg(sheet_name):
    if isinstance(sheet_name, str) and sheet_name.isdigit():
        return int(sheet_name)
    return sheet_name

def load_table(path, sheet_name):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        try:
            return pd.read_csv(path)
        except UnicodeDecodeError:
            return pd.read_csv(path, encoding="cp949")
        except Exception:
            return pd.read_csv(path, sep=None, engine="python")
    else:
        sheet_arg = _normalize_sheet_arg(sheet_name)
        df = pd.read_excel(path, sheet_name=sheet_arg)
        if isinstance(df, dict):
            first_key = next(iter(df))
            df = df[first_key]
        return df

def main(args):
    client = ensure_client()
    prompt = resolve_prompt(args.prompt)
    df = load_table(args.input_file, args.sheet_name)
    if "title" in df.columns and "content" in df.columns:
        df["__user_prompt"] = "[기사]\n\n제목: " + df["title"].fillna("") + "\n\n내용: " + df["content"].fillna("")
        input_col = "__user_prompt"
    else:
        input_col = args.input_col
    if input_col not in df.columns or args.label_col not in df.columns:
        raise ValueError(f"입력 파일에 `{input_col}`, `{args.label_col}` 열이 있는지 확인하세요. 실제 열: {list(df.columns)}")
    preds, start = [], time.time()
    wb = init_wandb(args, prompt, len(df))
    temperature = 0.4
    for _, row in df.iterrows():
        preds.append(ask(client, args.model, prompt["content"], str(row[input_col]),
                         temperature, args.top_p, args.max_tokens))
    labels = df[args.label_col].tolist()
    y_true = [to01(y, args.match_mode) for y in labels]
    y_pred = [to01(p, args.match_mode) for p in preds]
    tp = sum(1 for p,y in zip(y_pred,y_true) if p==1 and y==1)
    tn = sum(1 for p,y in zip(y_pred,y_true) if p==0 and y==0)
    fp = sum(1 for p,y in zip(y_pred,y_true) if p==1 and y==0)
    fn = sum(1 for p,y in zip(y_pred,y_true) if p==0 and y==1)
    precision = tp/(tp+fp) if (tp+fp)>0 else 0.0
    recall    = tp/(tp+fn) if (tp+fn)>0 else 0.0
    f1        = (2*precision*recall/(precision+recall)) if (precision+recall)>0 else 0.0
    accuracy  = (tp+tn)/max(1,len(y_true))
    correct_flags = [p==y for p,y in zip(y_pred,y_true)]
    os.makedirs("outputs", exist_ok=True)
    out_path = f"outputs/preds_{prompt['id']}_v{prompt['version']}.csv"
    out = df.copy()
    out["prediction"] = preds
    out["prediction_norm"] = [str(v) for v in y_pred]
    out["correct"] = correct_flags
    out.to_csv(out_path, index=False, encoding="utf-8-sig")
    cm_path = f"outputs/confusion_matrix_{prompt['id']}_v{prompt['version']}.csv"
    cm_df = pd.DataFrame([[tn, fp],[fn, tp]], columns=["pred_0","pred_1"], index=["true_0","true_1"])
    cm_df.to_csv(cm_path, encoding="utf-8-sig")
    elapsed = time.time() - start
    if wb:
        wandb.log({
            "accuracy": accuracy,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "rows": len(df),
            "elapsed_sec": elapsed
        })
        art1 = wandb.Artifact(name=f"preds_{prompt['id']}_v{prompt['version']}", type="predictions")
        art1.add_file(out_path); wandb.log_artifact(art1)
        art2 = wandb.Artifact(name=f"confusion_matrix_{prompt['id']}_v{prompt['version']}", type="analysis")
        art2.add_file(cm_path); wandb.log_artifact(art2)
        wandb.log({"confusion_matrix_preview": wandb.Table(data=cm_df.reset_index().values.tolist(),
                                                           columns=["true","pred_0","pred_1"])})
    print(f"[DONE] rows={len(df)} acc={accuracy:.4f} p={precision:.4f} r={recall:.4f} f1={f1:.4f} saved={out_path}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.getenv("MODEL","gpt-4o-mini"))
    ap.add_argument("--input-file", default="data/samples.csv")
    ap.add_argument("--sheet-name", default=None)
    ap.add_argument("--input-col", default="content")
    ap.add_argument("--label-col", default="label")
    ap.add_argument("--prompt", default="active")
    ap.add_argument("--temperature", type=float, default=0.4)
    ap.add_argument("--top_p", type=float, default=1.0)
    ap.add_argument("--max_tokens", type=int, default=1)
    ap.add_argument("--match-mode", choices=["exact","strip","casefold","alnum"], default="exact")
    args = ap.parse_args()
    main(args)
