import re
from fastapi import FastAPI, Form, Request
from twilio.rest import Client
from decouple import config, UndefinedValueError
import requests
import json

app = FastAPI()

# --- Config -----------------------------------------------------------
account_sid = config("TWILIO_ACCOUNT_SID")
auth_token  = config("TWILIO_AUTH_TOKEN")
client       = Client(account_sid, auth_token)
twilio_number = config("TWILIO_NUMBER")
dify_url      = config("DIFY_URL")
dify_api_key  = config("DIFY_API_KEY")

# Base URL for the document link API, e.g. https://dify-dev.bot-alex.com
# Derived automatically from DIFY_URL but can be overridden in .env
_url_parts    = dify_url.split("/v1/")[0]
dify_base_url = config("DIFY_BASE_URL", default=_url_parts)

try:
    bypass_allowlist = config("BYPASS_ALLOWLIST", default="false").lower() == "true"
except UndefinedValueError:
    bypass_allowlist = False

enrolled_numbers: list[str] = [
    "+14155238886",
    # "+65XXXXXXXX",
]

conversation_ids: dict[str, str] = {}


# --- Formatting helpers -----------------------------------------------

def md_to_whatsapp(text: str) -> str:
    """
    Convert Markdown to WhatsApp-compatible formatting.
    WhatsApp supports: *bold*, _italic_, ~strikethrough~
    It does NOT support: ## headers, [link](url), > blockquotes
    """
    # 2. Bold: **text** or __text__ → *text*  (do BEFORE headers)
    text = re.sub(r'\*\*(.+?)\*\*', r'*\1*', text)
    text = re.sub(r'__(.+?)__', r'*\1*', text)

    # 3. Headers: ### Foo → *Foo*  (do AFTER bold conversion)
    #    NOTE: do NOT add an italic conversion after this — single *bold* from
    #    headers/bold would get incorrectly re-converted to _italic_.
    text = re.sub(r'^#{1,6}\s+(.+)$', r'*\1*', text, flags=re.MULTILINE)

    # 4. Strikethrough: ~~text~~ → ~text~
    text = re.sub(r'~~(.+?)~~', r'~\1~', text)

    # 5. Links: [text](url) → text (url)
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1 (\2)', text)

    # 6. Blockquotes: > text → strip the >
    text = re.sub(r'^>\s?', '', text, flags=re.MULTILINE)

    # 7. Collapse 3+ blank lines into 2
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()


def get_document_url(document_id: str, bot_id: str) -> str | None:
    """
    Call the same generate-url endpoint the web app uses.
    Returns the URL string, or None if it fails.
    """
    if not document_id:
        return None
    endpoint = f"{dify_base_url}/dify/extensions/datasets/documents/generate-url"
    params   = {"document_id": document_id, "botId": bot_id}
    try:
        resp = requests.get(endpoint, params=params, timeout=10)
        print(f"[URL] GET {endpoint}?document_id={document_id}&botId={bot_id} → {resp.status_code} {resp.text[:200]!r}")
        if resp.ok:
            data = resp.json()
            if isinstance(data, dict):
                return data.get("url") or data.get("link") or data.get("presigned_url")
            if isinstance(data, str):
                return data
        else:
            print(f"[URL] non-OK response: {resp.status_code} {resp.text[:300]}")
    except Exception as e:
        print(f"[URL] request failed for {document_id}: {e}")
    return None


def normalize(s: str) -> str:
    """Lowercase and collapse all whitespace for fuzzy name matching."""
    return re.sub(r'\s+', ' ', s).strip().lower()


def cited_names_from_answer(raw_answer: str) -> set[str]:
    """
    Extract document names from inline citation tags in the raw Dify answer,
    e.g. [Some File.pdf, Page 2] or [Some File.xlsx].
    Returns normalized names for matching against the citations pool.
    """
    tags = re.findall(r'\[([^\]]+)\]', raw_answer)
    names = set()
    for tag in tags:
        name = re.sub(r',\s*Page\s*\d+$', '', tag).strip()
        names.add(normalize(name))
    return names


def build_sources_footer(documents: list[dict], bot_id: str, cited_names: set[str]) -> str:
    """
    Show all documents from the citations pool that have a real name,
    deduplicating by document_id. Skip null/unknown entries entirely.
    cited_names is unused here but kept for the log.
    """
    seen: set[str] = set()
    unique_docs: list[dict] = []

    for doc in documents:
        name = doc.get("document_name") or ""
        if not name:
            continue  # skip nulls
        did = doc.get("document_id") or doc.get("id") or ""
        key = did if did else normalize(name)
        if key in seen:
            continue
        seen.add(key)
        unique_docs.append(doc)

    if not unique_docs:
        return ""

    lines = ["\n\n*Reference Documents:*"]
    for i, doc in enumerate(unique_docs, 1):
        name = doc.get("document_name", "")
        did  = doc.get("document_id") or doc.get("id", "")
        url  = get_document_url(did, bot_id) if did else None
        if url:
            lines.append(f"{i}. {name}\n{url}")
        else:
            lines.append(f"{i}. {name}")
    return "\n".join(lines)


def send_whatsapp(to: str, body: str):
    """
    Send message, splitting only at paragraph breaks (\n\n) if over 1590 chars.
    Only hard-cuts a paragraph if it alone exceeds the limit.
    """
    limit = 1599
    if len(body) <= limit:
        parts = [body]
    else:
        parts = []
        current = ""
        for para in body.split("\n\n"):
            if len(para) > limit:
                if current:
                    parts.append(current.strip())
                    current = ""
                for i in range(0, len(para), limit):
                    parts.append(para[i:i+limit])
            elif len((current + "\n\n" + para) if current else para) <= limit:
                current = (current + "\n\n" + para) if current else para
            else:
                parts.append(current.strip())
                current = para
        if current:
            parts.append(current.strip())

    for i, part in enumerate(parts):
        msg = client.messages.create(
            from_=f"whatsapp:{twilio_number}",
            body=part,
            to=f"whatsapp:{to}",
        )
        print(f"[SENT] part {i+1}/{len(parts)} sid={msg.sid} length={len(part)}")


# --- Health check -------------------------------------------------------
@app.get("/")
async def index():
    return {"status": "ok", "bypass_allowlist": bypass_allowlist}


# --- Debug endpoints ----------------------------------------------------
@app.get("/debug/conversations")
async def debug_conversations():
    return {"conversation_ids": conversation_ids}


@app.delete("/debug/conversations/{number}")
async def reset_conversation(number: str):
    full_number = f"+{number.lstrip('+')}"
    removed = conversation_ids.pop(full_number, None)
    return {"removed": full_number, "had_conversation": removed is not None}


# --- Main WhatsApp webhook ----------------------------------------------
@app.post("/message")
async def reply(request: Request, Body: str = Form()):
    form_data = await request.form()
    whatsapp_number = form_data["From"].split("whatsapp:")[-1]

    print(f"[IN]  From: {whatsapp_number}  Body: {Body!r}")

    if not bypass_allowlist and whatsapp_number not in enrolled_numbers:
        print(f"[BLOCKED] {whatsapp_number} not in enrolled list")
        send_whatsapp(whatsapp_number, "You are not enrolled in this test service.")
        return ""

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {dify_api_key}",
    }
    payload = {
        "inputs": {},
        "query": Body,
        "response_mode": "streaming",
        "conversation_id": conversation_ids.get(whatsapp_number, ""),
        "user": whatsapp_number,
    }

    print(f"[DIFY] POST {dify_url}  conversation_id={payload['conversation_id']!r}")

    try:
        response = requests.post(
            dify_url,
            headers=headers,
            data=json.dumps(payload),
            stream=True,
            timeout=60,
        )
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"[ERROR] Dify request failed: {e}")
        send_whatsapp(whatsapp_number, "Sorry, I couldn't reach the AI backend. Please try again.")
        return ""

    answer: list[str] = []
    citation_documents: list[dict] = []  # populated from Citations Block node
    bot_id: str = ""                     # captured from Citations Block inputs

    for line in response.iter_lines():
        if not line:
            continue
        decoded = line.decode("utf-8")
        if decoded.startswith("data: "):
            decoded = decoded[6:]
        try:
            chunk = json.loads(decoded)

            if "conversation_id" in chunk:
                conversation_ids[whatsapp_number] = chunk["conversation_id"]

            event = chunk.get("event", "")
            data  = chunk.get("data", {})

            # Extract the answer text
            for key in ("answer", "message", "text"):
                if key in chunk:
                    answer.append(chunk[key])
                    break

            # Extract citations from the Citations Block node_finished event
            if event == "node_finished" and isinstance(data, dict):
                inputs  = data.get("inputs") or {}
                outputs = data.get("outputs") or {}

                # Grab botId from the Citations Block inputs
                if not bot_id and isinstance(inputs, dict):
                    bot_id = inputs.get("botId", "")

                # The Citations Block outputs a JSON string under "text" or "json"
                for field in ("json", "text"):
                    raw = outputs.get(field)
                    if not raw:
                        continue
                    try:
                        parsed = raw if isinstance(raw, list) else json.loads(raw)
                        if isinstance(parsed, list):
                            for item in parsed:
                                for doc in item.get("final_documents", []):
                                    citation_documents.append(doc)
                        break
                    except (json.JSONDecodeError, AttributeError):
                        continue

        except json.JSONDecodeError:
            print(f"[DIFY] non-JSON line: {decoded!r}")

    merged = "".join(answer)
    print(f"[OUT raw] {merged!r}")

    if not merged:
        print("[WARN] Empty answer from Dify")
        send_whatsapp(whatsapp_number, "I couldn't generate a response. Please try again.")
        return ""

    cited_names = cited_names_from_answer(merged)
    print(f"[CITATIONS] pool={[d.get('document_name') for d in citation_documents]}  botId={bot_id!r}")
    print(f"[CITED IN ANSWER] {cited_names}")  # informational only

    formatted = md_to_whatsapp(merged)
    sources   = build_sources_footer(citation_documents, bot_id, cited_names)
    final_msg = formatted + sources

    print(f"[OUT formatted] {final_msg!r}")
    send_whatsapp(whatsapp_number, final_msg)

    print(f"[STATE] conversation_ids={conversation_ids}")
    return ""
