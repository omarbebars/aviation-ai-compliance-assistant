"""Web UI: run the agent, review checklist items, come back to any run by its thread id.

streamlit run app.py
"""

import sqlite3
import uuid

import streamlit as st
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from compliance_assistant.agent.graph import build
from compliance_assistant.retrieval import ROOT

PROPOSED = ":orange-badge[Proposed Issue 03, not binding]"


@st.cache_resource
def graph():
    conn = sqlite3.connect(ROOT / "data" / "checkpoints.sqlite", check_same_thread=False)
    return build(SqliteSaver(conn))


def config(tid: str) -> dict:
    return {"configurable": {"thread_id": tid}}


def run(tid: str, payload, message: str) -> None:
    with st.spinner(message):
        graph().invoke(payload, config(tid))
    st.rerun()


def review_form(tid: str, pending: dict) -> None:
    st.subheader("Review each item before it is final")
    with st.form("review"):
        decisions = []
        for n, it in enumerate(pending["items"], 1):
            st.markdown(f"**{n}. {it['requirement']}**")
            for c in it["citations"]:
                badge = f" {PROPOSED}" if c["chunk_id"].startswith("easa_cp3") else ""
                st.markdown(f"> {c['quote']}\n\n`{c['chunk_id']}`{badge}")
            action = st.radio("Decision", ["approve", "reject", "edit"], key=f"a{n}",
                              horizontal=True)
            text = st.text_area("New text (used only with edit)", it["requirement"], key=f"t{n}")
            comment = st.text_input("Comment (saved in the audit record)", key=f"c{n}")
            decisions.append({"action": action, "text": text if action == "edit" else None,
                              "comment": comment})
            st.divider()
        revise = st.text_area("Or reject the whole draft and ask for a new one (your feedback):")
        submitted = st.form_submit_button("Submit review", type="primary")
    if pending.get("dropped"):
        with st.expander(f"{len(pending['dropped'])} item(s) removed: citations failed verification"):
            st.json(pending["dropped"])
    if submitted:
        resume = {"revise": revise} if revise.strip() else {"decisions": decisions}
        run(tid, Command(resume=resume), "Applying your review...")


def show_result(result: dict) -> None:
    for n, it in enumerate(result["items"], 1):
        badge = f" {PROPOSED}" if it["proposed"] else ""
        st.markdown(f"**{n}. {it['requirement']}**{badge}")
        for c in it["citations"]:
            page = f", p. {c['page']}" if c["page"] else ""
            st.markdown(f"> {c['quote']}\n\n{c['source']}, **{c['section']}**{page}")
        dec = it["review"]
        if dec.get("action") != "not reviewed":
            st.caption(f"Review: {dec['action']}" + (f" ({dec['comment']})" if dec.get("comment") else ""))
    if result["dropped_by_verifier"]:
        with st.expander(f"{len(result['dropped_by_verifier'])} item(s) removed: "
                         "citations failed verification"):
            st.json(result["dropped_by_verifier"])
    with st.expander("Search queries used"):
        st.write(result["queries"])
    st.warning(result["disclaimer"])


st.set_page_config(page_title="Aviation AI Compliance Assistant", layout="wide")
st.title("Aviation AI Compliance Assistant")
st.caption("Answers only from the EU AI Act, EASA AI Concept Paper Issue 02 and proposed Issue 03. "
           "Every quote is checked word for word against the source.")

with st.sidebar:
    st.subheader("Open an earlier run")
    typed = st.text_input("Thread id")
    if st.button("Open") and typed.strip():
        st.session_state.tid = typed.strip()

mode = st.radio("Mode", ["checklist", "question"], horizontal=True,
                format_func={"checklist": "Checklist for an AI system", "question": "Question"}.get)
label = "Describe the AI system" if mode == "checklist" else "Your question"
request = st.text_area(label, height=140)
if st.button("Run", type="primary") and request.strip():
    st.session_state.tid = uuid.uuid4().hex[:12]
    run(st.session_state.tid, {"request": request, "mode": mode},
        "Searching, drafting and checking citations (about a minute)...")

tid = st.session_state.get("tid")
if not tid:
    st.stop()
state = graph().get_state(config(tid))
if not state.values:
    st.error(f"No run with thread id {tid}.")
    st.stop()
st.divider()
st.caption(f"Request: {state.values['request']}  \nThread id: `{tid}` (keep it to reopen this run)")
if state.interrupts:
    review_form(tid, state.interrupts[0].value)
elif state.values.get("refusal"):
    st.info(state.values["refusal"])
elif state.values.get("result"):
    show_result(state.values["result"])
