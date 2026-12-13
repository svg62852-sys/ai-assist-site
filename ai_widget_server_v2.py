            config = get_client(client_id)
            origin = self.headers.get("Origin")

            # A same-origin GET may omit the Origin header. Allow that only for
            # a known client ID. Cross-origin browser requests still must match
            # this client's explicit allowed_origins list.
            if not config or (origin and not origin_allowed(origin, config)):
                self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                return

            self.send_json(200, {
                "name": str(config.get("name", "AI-консультант"))[:100],
                "subtitle": str(config.get("subtitle", "Ответим на ваши вопросы"))[:120],
                "greeting": str(config.get("greeting", "Здравствуйте! Чем могу помочь?"))[:500],
                "theme_color": str(config.get("theme_color", "#111827"))[:30],
            }, allowed_origin=origin if origin else None)
            return

        self.send_error(404)

    def do_POST(self):
        data = self.read_json()
        origin = self.headers.get("Origin")

        if self.path == "/api/chat":
            client_id = data.get("client_id")
            if client_id:
                config = get_client(client_id)
                if not config or not origin_allowed(origin, config):
                    self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                    return
                system_prompt = config.get("system_prompt")
                if not isinstance(system_prompt, str) or not system_prompt.strip():
                    self.send_json(500, {"error": "Client prompt is not configured"}, origin)
                    return
                reply = ask_openrouter(system_prompt, data.get("history", []))
                self.send_json(200, {"reply": reply}, allowed_origin=origin)
                return

            # Keep the existing homepage demo working with its niche selector.
            niche = data.get("niche", "studio")
            system_prompt = NICHE_PROMPTS.get(niche, NICHE_PROMPTS["studio"])
            reply = ask_openrouter(system_prompt, data.get("history", []))
            self.send_json(200, {"reply": reply})
            return

        if self.path == "/api/lead":
            client_id = data.get("client_id")
            name = str(data.get("name", "")).strip()[:100]
            contact = str(data.get("phone", "")).strip()[:100]
            if not name or not contact:
                self.send_json(400, {"error": "Name and contact are required"})
                return

            record = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "name": name,
                "contact": contact,
            }

            if client_id:
                config = get_client(client_id)
                if not config or not origin_allowed(origin, config):
                    self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                    return
                record["client_id"] = client_id
                record["company"] = str(config.get("name", ""))[:100]
                try:
                    LEADS_DIR.mkdir(parents=True, exist_ok=True)
                    with (LEADS_DIR / f"{client_id}.jsonl").open("a", encoding="utf-8") as f:
                        f.write(json.dumps(record, ensure_ascii=False) + "\n")
                except Exception as exc:
                    print("Could not save lead:", repr(exc))
                    self.send_json(500, {"error": "Could not save lead"}, allowed_origin=origin)
                    return
                print("NEW CLIENT LEAD:", json.dumps(record, ensure_ascii=False))
                self.send_json(200, {"status": "ok"}, allowed_origin=origin)
                return

            # Keep the current homepage's own lead form compatible.
            try:
                with (BASE_DIR / "leads.txt").open("a", encoding="utf-8") as f:
                    f.write(f"[{record['created_at']}] Имя: {name} | Контакт: {contact}\n")
            except Exception as exc:
                print("Could not save homepage lead:", repr(exc))
                self.send_json(500, {"error": "Could not save lead"})
                return
            print("NEW HOMEPAGE LEAD:", name, contact)
            self.send_json(200, {"status": "ok"})
            return

        self.send_error(404)


if __name__ == "__main__":
    print(f"AI-Assist multi-tenant server listening on 0.0.0.0:{PORT}")
    print(f"Loaded client IDs: {', '.join(CLIENTS.keys()) or '(none)'}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
