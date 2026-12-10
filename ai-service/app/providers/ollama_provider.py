import base64

from app.providers.base import Provider, ProviderReply


class OllamaProvider(Provider):
    def request(self, system, content, schema, image=None):
        user = {"role": "user", "content": content}
        if image is not None:
            user["images"] = [base64.b64encode(image).decode("ascii")]
        model = self.settings.vision_model if image is not None else self.settings.llm_model
        response = self.client.post(
            self.settings.ollama_base_url.rstrip("/") + "/api/chat",
            json={
                "model": model,
                "stream": False,
                "format": schema,
                "keep_alive": self.settings.ollama_keep_alive,
                "options": {
                    "num_ctx": self.settings.ollama_num_ctx,
                    "num_predict": self.settings.ollama_num_predict,
                    "num_thread": self.settings.ollama_num_thread,
                    "temperature": self.settings.ollama_temperature,
                    "repeat_penalty": self.settings.ollama_repeat_penalty,
                },
                "messages": [{"role": "system", "content": system}, user],
            },
        )
        response.raise_for_status()
        data = response.json()
        return ProviderReply(
            data["message"]["content"],
            data.get("model", model),
            data.get("prompt_eval_count"),
            data.get("eval_count"),
            truncated=data.get("done_reason") == "length",
        )
