from app.providers.base import Provider, ProviderReply
from app.schemas.errors import ServiceError


class GeminiProvider(Provider):
    def __init__(self, settings):
        super().__init__(settings)
        self.sdk = None
        try:
            from google import genai
            from google.genai import types

            if settings.gemini_api_key.get_secret_value():
                self.sdk = genai.Client(
                    api_key=settings.gemini_api_key.get_secret_value(),
                    http_options=types.HttpOptions(
                        timeout=int(settings.request_timeout_seconds * 1000),
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
        except ImportError:
            pass

    def configured(self, vision=False):
        return super().configured(vision) and self.sdk is not None

    def request(self, system, content, schema, image=None):
        from google.genai import errors, types

        contents = [content]
        if image is not None:
            contents.append(types.Part.from_bytes(data=image, mime_type="image/png"))
        model = self.settings.vision_model if image is not None else self.settings.llm_model
        try:
            response = self.sdk.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    response_mime_type="application/json",
                    response_json_schema=schema,
                ),
            )
        except errors.APIError as exc:
            raise ServiceError(
                "provider_error",
                "Gemini request failed.",
                retryable=exc.code in {408, 429, 500, 502, 503, 504},
            ) from exc
        usage = response.usage_metadata
        return ProviderReply(
            response.text,
            response.model_version or model,
            usage.prompt_token_count if usage else None,
            usage.candidates_token_count if usage else None,
        )

    def close(self):
        super().close()
        if self.sdk:
            self.sdk.close()
