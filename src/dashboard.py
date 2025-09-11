\
import glob, os, streamlit as st, pandas as pd

st.set_page_config(page_title="Dacon LLM Dashboard (Local)", layout="wide")
st.title("Local Dashboard (fallback when W&B disabled)")

files = sorted(glob.glob("outputs/preds_*.csv"), key=os.path.getmtime, reverse=True)
if not files:
    st.info("No outputs found in ./outputs. 먼저 src/run.py를 실행하세요.")
    st.stop()

sel = st.selectbox("결과 파일 선택", files)
df = pd.read_csv(sel)
st.write(f"**파일**: {sel}  |  **행수**: {len(df)}")

if "correct" in df.columns:
    acc = df["correct"].mean()
    st.metric("Accuracy", f"{acc:.4f}")

st.subheader("샘플(상위 200행)")
st.dataframe(df.head(200))
