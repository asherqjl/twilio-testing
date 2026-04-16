# twilio-testing

Local test environment for connecting Dify to WhatsApp via the Twilio Sandbox.

---

## Prerequisites

| Tool | Install |
|------|---------|
| Python 3.10+ | https://python.org |
| ngrok | https://ngrok.com/download (free account needed) |
| Twilio account | https://console.twilio.com (free trial is fine) |
| Dify app | Running locally or on a server |

---

## 1 — Install dependencies

```bash
cd twilio-testing
pip install -r requirements.txt
```

---

## 2 — Configure environment

```bash
cp .env.example .env
```

Edit `.env` and fill in your real values:

| Variable | Where to find it |
|----------|-----------------|
| `TWILIO_ACCOUNT_SID` | Twilio Console → Account Info |
| `TWILIO_AUTH_TOKEN` | Twilio Console → Account Info |
| `TWILIO_NUMBER` | Keep `+14155238886` for the Sandbox |
| `DIFY_URL` | Dify app → API Access → endpoint (ends in `/v1/chat-messages`) |
| `DIFY_API_KEY` | Dify app → API Access → API Key |
| `BYPASS_ALLOWLIST` | `true` lets ANY number message the bot during testing |

---

## 3 — Start the server

```bash
bash start.sh
# or on Windows:
uvicorn main:app --reload --port 8000
```

---

## 4 — Expose it with ngrok

In a **separate terminal**:

```bash
ngrok http 8000
```

Copy the `Forwarding` HTTPS URL, e.g.:
```
https://abcd-1234.ngrok-free.app
```

---

## 5 — Configure the Twilio Sandbox

1. Go to **Twilio Console → Messaging → Try it out → Send a WhatsApp message**
2. Under **Sandbox settings**, set:
   - **When a message comes in** → `https://abcd-1234.ngrok-free.app/message`  
   - Method: `HTTP POST`
3. Save.

---

## 6 — Join the Sandbox from your phone

1. On the same Twilio Sandbox page, note the join code, e.g. `join <word>-<word>`
2. On your phone, open WhatsApp and message **+1 415 523 8886**
3. Send: `join <word>-<word>`
4. You should receive a confirmation from Twilio.

---

## 7 — Test it

Send any WhatsApp message to **+1 415 523 8886** — your server will receive it, forward it to Dify, and reply.

Watch the server logs in your terminal to see the full request/response flow.

---

## Debug endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Health check |
| `GET /debug/conversations` | See all active conversation IDs |
| `DELETE /debug/conversations/{number}` | Reset conversation for a number (e.g. `6591234567`) |

---

## Troubleshooting

**Twilio shows "no response" or webhook error**
- Make sure ngrok is running and the URL in Twilio matches exactly (include `/message`)
- Check uvicorn logs for errors

**Dify returns empty answer**
- Verify `DIFY_URL` ends with `/v1/chat-messages`
- Confirm `DIFY_API_KEY` matches the app in Dify
- Check that the Dify app is published/enabled

**Number not enrolled error**
- Set `BYPASS_ALLOWLIST=true` in `.env` during testing

**ngrok free plan shows a browser warning**
- Twilio needs a clean HTTPS URL; use `ngrok http --host-header=rewrite 8000` or upgrade to ngrok paid
