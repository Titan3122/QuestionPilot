"""Questionnaires: upload, preview, start, progress, questions, export, delete (Implements F-22 to F-24, F-30 to F-34)."""
import base64
import json
import re

import boto3
from botocore.config import Config
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from common import config, present, store, workbook
from common.errors import ApiError, bad_request, conflict, not_found
from common.http import Router
from common.validation import validate

router = Router()
_s3 = _sfn = None
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
UPLOAD_SPEC = {"filename": {"required": True, "min": 6, "max": 150}, "size": {"type": "int", "required": True, "min": 1, "max": config.MAX_QUESTIONNAIRE_BYTES},
               "customer": {"max": 100}}
START_SPEC = {"sheet": {"max": 100}, "header_row": {"type": "int", "min": 1}, "question_column": {"type": "int", "min": 1},
              "answer_column": {"type": "int", "min": 1, "nullable": True}}
STARTABLE = ("UPLOADING", "UPLOADED", "FAILED")


def s3():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3", config=Config(signature_version="s3v4"))
    return _s3


def sfn():
    global _sfn
    if _sfn is None:
        _sfn = boto3.client("stepfunctions")
    return _sfn


def tbl():
    return store.table(config.T_QUESTIONNAIRES)


def load(req, qid, admin_only_owner=False):
    item = tbl().get_item(Key={"questionnaire_id": qid}).get("Item")
    if not item or not (req.is_admin or item.get("created_by") == req.user_id):
        raise not_found("Questionnaire")  # other users' questionnaires are invisible, not "forbidden"
    return item


def source_key(item):
    return f"uploads/{item['questionnaire_id']}/{item['filename']}"


def read_workbook(item) -> bytes:
    try:
        head = s3().head_object(Bucket=config.env("QUESTIONNAIRES_BUCKET"), Key=source_key(item))
    except ClientError:
        raise bad_request("The file has not been uploaded yet")
    if head["ContentLength"] > config.MAX_QUESTIONNAIRE_BYTES:
        raise bad_request("The file is larger than 5 MB")
    return s3().get_object(Bucket=config.env("QUESTIONNAIRES_BUCKET"), Key=source_key(item))["Body"].read()


@router.route("GET", "/api/questionnaires")
def list_questionnaires(req):
    status = req.query.get("status")
    mine = req.query.get("mine", "").lower() == "true"
    items = store.scan_all(tbl())
    if not req.is_admin or mine:
        items = [i for i in items if i.get("created_by") == req.user_id]
    if status:
        items = [i for i in items if i["status"] == status]
    items.sort(key=lambda i: i.get("created_at", ""), reverse=True)
    settings = store.get_settings()
    return {"items": [present.questionnaire(i, settings) for i in items]}


@router.route("POST", "/api/questionnaires/upload-url")
def upload_url(req):
    d = validate(req.json(), UPLOAD_SPEC)
    filename = re.sub(r"[^A-Za-z0-9 ._()\-]", "_", d["filename"].replace("\\", "/").split("/")[-1])
    if not filename.lower().endswith(".xlsx"):
        raise bad_request("Only .xlsx workbooks are supported", field="filename")
    qid = store.new_id()
    item = {"questionnaire_id": qid, "name": filename[:-5], "customer": d.get("customer", ""), "filename": filename, "status": "UPLOADING",
            "created_by": req.user_id, "created_by_name": req.name, "created_at": store.now(), "total_questions": 0, "answered": 0,
            "auto_approved": 0, "needs_review": 0, "reviewed": 0}
    tbl().put_item(Item=item)
    url = s3().generate_presigned_url("put_object", ExpiresIn=config.UPLOAD_URL_TTL, Params={
        "Bucket": config.env("QUESTIONNAIRES_BUCKET"), "Key": source_key(item), "ContentType": XLSX, "ContentLength": d["size"]})
    return {"questionnaire_id": qid, "upload_url": url, "headers": {"Content-Type": XLSX}, "expires_in": config.UPLOAD_URL_TTL}


@router.route("POST", "/api/questionnaires/{questionnaire_id}/preview")
def preview(req):
    item = load(req, req.path_params["questionnaire_id"])
    if item["status"] not in ("UPLOADING", "UPLOADED", "FAILED"):
        raise conflict("This questionnaire has already been started")
    data = read_workbook(item)
    sheet = req.query.get("sheet")
    header = req.int_query("header_row", None, 1, 200) if req.query.get("header_row") else None
    res = workbook.preview(data, sheet, header)
    if res["question_count"] == 0:
        raise bad_request(f"No text found in column {res['question_column']}", column=res["question_column"])
    tbl().update_item(Key={"questionnaire_id": item["questionnaire_id"]}, UpdateExpression="SET #s = :s",
                      ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "UPLOADED"})
    return res


@router.route("POST", "/api/questionnaires/{questionnaire_id}/start")
def start(req):
    item = load(req, req.path_params["questionnaire_id"])
    if item["status"] not in STARTABLE:
        raise conflict("This questionnaire cannot be started in its current state")
    d = validate(req.json() if req.event.get("body") else {}, START_SPEC)
    if all(k in item for k in ("sheet", "header_row", "question_column")) and not d:
        cfg = {k: item.get(k) for k in ("sheet", "header_row", "question_column", "answer_column")}  # restart: reuse mapping
        cfg = {k: (int(v) if isinstance(v, (int,)) or hasattr(v, "to_integral_value") else v) for k, v in cfg.items()}
    else:
        data = read_workbook(item)
        auto = workbook.preview(data, d.get("sheet"), d.get("header_row"))
        cfg = {"sheet": d.get("sheet", auto["sheet"]), "header_row": d.get("header_row", auto["header_row"]),
               "question_column": d.get("question_column", auto["question_column"]),
               "answer_column": d["answer_column"] if "answer_column" in d else auto["answer_column"]}
        rows = workbook.read_questions(data, cfg["sheet"], cfg["header_row"], cfg["question_column"])  # validates the mapping
        if cfg["answer_column"] and cfg["answer_column"] == cfg["question_column"]:
            raise bad_request("The answer column must differ from the question column")
        item["total_questions"] = len(rows)
    ex = sfn().start_execution(stateMachineArn=config.env("STATE_MACHINE_ARN"), input=json.dumps({"questionnaire_id": item["questionnaire_id"]}))
    tbl().update_item(Key={"questionnaire_id": item["questionnaire_id"]},
                      UpdateExpression="SET #s = :s, sheet = :sh, header_row = :h, question_column = :q, answer_column = :a, execution_arn = :x, #e = :n, total_questions = :t REMOVE task_token",
                      ExpressionAttributeNames={"#s": "status", "#e": "error"},
                      ExpressionAttributeValues={":s": "PROCESSING", ":sh": cfg["sheet"], ":h": cfg["header_row"], ":q": cfg["question_column"],
                                                 ":a": cfg["answer_column"], ":x": ex["executionArn"], ":n": None, ":t": item.get("total_questions", 0)})
    item = tbl().get_item(Key={"questionnaire_id": item["questionnaire_id"]})["Item"]
    return 202, present.questionnaire(item, store.get_settings())


@router.route("GET", "/api/questionnaires/{questionnaire_id}")
def get_questionnaire(req):
    return present.questionnaire(load(req, req.path_params["questionnaire_id"]), store.get_settings())


@router.route("DELETE", "/api/questionnaires/{questionnaire_id}")
def delete_questionnaire(req):
    item = load(req, req.path_params["questionnaire_id"])
    qid = item["questionnaire_id"]
    if item.get("execution_arn") and item["status"] in ("PROCESSING", "IN_REVIEW"):
        try:
            sfn().stop_execution(executionArn=item["execution_arn"], cause="Questionnaire deleted")
        except ClientError:
            pass
    questions = store.table(config.T_QUESTIONS)
    with questions.batch_writer() as bw:
        for q in store.scan_all(questions, FilterExpression=Attr("questionnaire_id").eq(qid), ProjectionExpression="questionnaire_id, #r",
                                ExpressionAttributeNames={"#r": "row"}):
            bw.delete_item(Key={"questionnaire_id": qid, "row": q["row"]})
    tasks = store.table(config.T_TASKS)
    for t in tasks.query(IndexName="questionnaire-index", KeyConditionExpression=Key("questionnaire_id").eq(qid))["Items"]:
        tasks.delete_item(Key={"task_id": t["task_id"]})
    bucket = config.env("QUESTIONNAIRES_BUCKET")
    for prefix in (f"uploads/{qid}/", f"exports/{qid}/"):
        for o in s3().list_objects_v2(Bucket=bucket, Prefix=prefix).get("Contents", []):
            s3().delete_object(Bucket=bucket, Key=o["Key"])
    tbl().delete_item(Key={"questionnaire_id": qid})
    return 204, None


@router.route("GET", "/api/questionnaires/{questionnaire_id}/questions")
def list_questions(req):
    item = load(req, req.path_params["questionnaire_id"])
    limit = req.int_query("limit", 100, 1, 200)
    kwargs = {"KeyConditionExpression": Key("questionnaire_id").eq(item["questionnaire_id"]), "Limit": limit}
    status = req.query.get("status")
    if status:
        kwargs["FilterExpression"] = Attr("status").eq(status)
        kwargs.pop("Limit")  # filter applies after the page is read, so read everything and cut below
    if req.query.get("next_token"):
        try:
            kwargs["ExclusiveStartKey"] = json.loads(base64.urlsafe_b64decode(req.query["next_token"]))
            kwargs["ExclusiveStartKey"]["row"] = int(kwargs["ExclusiveStartKey"]["row"])
        except (ValueError, KeyError):
            raise bad_request("Invalid next_token")
    res = store.table(config.T_QUESTIONS).query(**kwargs)
    items = res["Items"][:limit] if status else res["Items"]
    more = res.get("LastEvaluatedKey") if not status else None
    if status and len(res["Items"]) > limit:
        more = {"questionnaire_id": item["questionnaire_id"], "row": int(items[-1]["row"])}
    token = base64.urlsafe_b64encode(json.dumps(more, default=int).encode()).decode() if more else None
    return {"items": [present.question(i) for i in items], "next_token": token}


@router.route("GET", "/api/questionnaires/{questionnaire_id}/export-url")
def export_url(req):
    item = load(req, req.path_params["questionnaire_id"])
    if item["status"] != "COMPLETED" or not item.get("export_key"):
        raise conflict("The questionnaire is not completed yet", "NOT_COMPLETED")
    url = s3().generate_presigned_url("get_object", ExpiresIn=config.UPLOAD_URL_TTL, Params={
        "Bucket": config.env("QUESTIONNAIRES_BUCKET"), "Key": item["export_key"],
        "ResponseContentDisposition": f'attachment; filename="{item["name"]}-answered.xlsx"'})
    return {"url": url, "expires_in": config.UPLOAD_URL_TTL}


handler = router.handler
