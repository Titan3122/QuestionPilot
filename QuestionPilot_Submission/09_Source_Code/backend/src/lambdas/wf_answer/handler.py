"""Workflow step 2 (one call per question): reuse a library answer or generate one, score it, route it
(Implements F-25, F-26, F-27, F-28, F-29)."""
import logging

from common import bedrock, config, library, rag, store

log = logging.getLogger()
log.setLevel(logging.INFO)


def _counters(qid, **adds):
    expr = "ADD " + ", ".join(f"{k} :{k}" for k in adds)
    store.table(config.T_QUESTIONNAIRES).update_item(Key={"questionnaire_id": qid}, UpdateExpression=expr,
                                                     ExpressionAttributeValues={f":{k}": v for k, v in adds.items()})


def decide(conf: float, sufficient: bool, threshold: float) -> str:
    return "AUTO_APPROVED" if sufficient and conf >= threshold else "NEEDS_REVIEW"


def process(qid: str, row: int, settings=None):
    settings = settings or store.get_settings()
    qtable = store.table(config.T_QUESTIONS)
    q = qtable.get_item(Key={"questionnaire_id": qid, "row": row}).get("Item")
    if not q or q["status"] != "PENDING":
        return {"skipped": True}  # already done (restart after failure)
    text = q["text"]
    result = {"answer": "", "category": "general", "confidence": 0.0, "sources": [], "origin": "DOCUMENTS", "sufficient": False}
    try:
        emb = bedrock.embed(text)
        match = rag.find_library_match(emb)
        if match and match["similarity"] >= settings["reuse_similarity"]:  # F-25
            result.update(answer=match["answer_text"], category=match["category"], confidence=round(match["similarity"], 3),
                          sources=rag.library_sources(match["answer_id"]), origin="LIBRARY", sufficient=True, library_answer_id=match["answer_id"])
            from common import db
            db.execute("UPDATE library_answers SET use_count = use_count + 1 WHERE answer_id = :a", {"a": match["answer_id"]})
        else:
            chunks = rag.search_chunks(emb)
            if chunks:
                gen = rag.generate(text, chunks)  # F-26, F-27
                result.update(answer=gen["answer"], category=gen["category"], confidence=gen["confidence"], sources=gen["sources"],
                              sufficient=gen["sufficient"] and bool(gen["answer"]))
    except Exception as e:  # a model or database problem must not fail the whole questionnaire
        log.error("Question %s/%s failed: %s", qid, row, type(e).__name__)
        result.update(answer="", sufficient=False, confidence=0.0)
        emb = None
    status = decide(result["confidence"], result["sufficient"], settings["auto_approve_threshold"])  # F-28
    values = {":a": result["answer"], ":c": result["category"], ":cf": store.dec(result["confidence"]), ":l": rag.level(result["confidence"]),
              ":s": status, ":o": result["origin"], ":src": store.dec(result["sources"])}
    set_expr = "SET answer = :a, category = :c, confidence = :cf, confidence_level = :l, #st = :s, origin = :o, sources = :src"
    if status == "AUTO_APPROVED":
        if result["origin"] == "DOCUMENTS" and emb is not None:  # new approved knowledge goes to the library
            try:  # F-50: duplicate check before the library grows
                library.save_with_dedup(text, result["answer"], result["category"], emb, "system", result["sources"], qid, settings)
            except Exception as e:
                log.error("Duplicate check failed for %s/%s: %s", qid, row, type(e).__name__)
                rag.add_library_answer(store.new_id(), text, result["answer"], result["category"], emb, "system", result["sources"], qid)
        qtable.update_item(Key={"questionnaire_id": qid, "row": row}, UpdateExpression=set_expr,
                           ExpressionAttributeNames={"#st": "status"}, ExpressionAttributeValues=values)
        _counters(qid, answered=1, auto_approved=1)
    else:
        assignee = store.pick_reviewer(result["category"], settings)  # F-29
        task = store.create_task(type="REVIEW", title=text, category=result["category"], assignee=assignee, questionnaire_id=qid,
                                 extra={"row_number": row, "question": text, "draft_answer": result["answer"], "confidence": result["confidence"],
                                        "sources": result["sources"]})
        qtable.update_item(Key={"questionnaire_id": qid, "row": row}, ExpressionAttributeNames={"#st": "status"},
                           UpdateExpression=set_expr + ", assigned_to = :as, task_id = :t",
                           ExpressionAttributeValues={**values, ":as": assignee["name"] if assignee else None, ":t": task["task_id"]})
        _counters(qid, answered=1, needs_review=1)
    return {"row": row, "status": status}


def handler(event, context=None):
    return process(event["questionnaire_id"], int(event["row"]))
