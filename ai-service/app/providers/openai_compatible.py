import base64

from app.providers.base import Provider, ProviderReply, strict_schema


class OpenAICompatible(Provider):
    def request(self, system, content, schema, image=None):
        user_content = [{"type": "text", "text": content}]
        if image is not None:
            encoded = base64.b64encode(image).decode("ascii")
            user_content.append(
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + encoded}}
            )
        model = self.settings.vision_model if image is not None else self.settings.llm_model
        response = self.client.post(
            self.settings.llm_base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": "Bearer " + self.settings.llm_api_key.get_secret_value()},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_content},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "evidence_output",
                        "strict": True,
                        "schema": strict_schema(schema),
                    },
                },
            },
        )
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage") or {}
        return ProviderReply(
            data["choices"][0]["message"]["content"],
            data.get("model", model),
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
        )
