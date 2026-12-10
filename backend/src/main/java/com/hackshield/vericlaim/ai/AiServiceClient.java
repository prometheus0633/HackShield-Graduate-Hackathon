package com.hackshield.vericlaim.ai;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.util.HexFormat;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * HTTP client for the team's Python AI service ({@code ai-service/}), contract
 * {@code ai-service/JAVA_HANDOFF.md}: {@code /extract/form}, {@code /extract/document},
 * {@code /extract/image} and {@code /analyze/contract}, each answering an AgentResult envelope.
 *
 * <p>Off unless {@code vericlaim.ai.vision-service-url} is set. No retries here: the service already
 * retries model calls, and the handoff asks callers not to multiply them.
 *
 * <p>Answers are cached by the hash of what was sent, because the evaluation and its sensitivity
 * sweep replay the same files many times and a CPU-run model takes up to minutes per image. An answer
 * is not cached when it reports a transient or configuration problem (no model, timeout, provider
 * error, truncated output, or any error marked retryable), so a service that recovers is used again.
 */
@Component
public class AiServiceClient {

    private static final Logger log = LoggerFactory.getLogger(AiServiceClient.class);
    /** The service accepts 1-128 ASCII letters, digits, dot, underscore or hyphen. */
    private static final Pattern IDENTIFIER = Pattern.compile("[A-Za-z0-9._-]{1,128}");
    private static final Set<String> NOT_CACHEABLE = Set.of(
            "provider_unavailable", "provider_timeout", "provider_error", "model_output_truncated");
    private static final int CACHE_LIMIT = 2_000;

    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;
    private final HttpClient httpClient;
    private final Map<String, JsonNode> cache = new ConcurrentHashMap<>();

    public AiServiceClient(VeriClaimProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.httpClient = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
    }

    public boolean isAvailable() {
        return baseUrl() != null;
    }

    /** The configured base URL without a trailing slash, or null when the service is not used. */
    public String baseUrl() {
        String url = properties.getAi().getVisionServiceUrl();
        if (url == null || url.isBlank()) {
            return null;
        }
        url = url.trim();
        return url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    public static boolean isValidIdentifier(String value) {
        return value != null && IDENTIFIER.matcher(value).matches();
    }

    /** Turns a file name into an identifier the service accepts. */
    public static String identifier(String raw) {
        String cleaned = raw == null ? "" : raw.replaceAll("[^A-Za-z0-9._-]", "_");
        if (cleaned.isEmpty()) {
            cleaned = "item";
        }
        return cleaned.length() > 128 ? cleaned.substring(cleaned.length() - 128) : cleaned;
    }

    public JsonNode extractForm(String claimId, Map<String, Object> form) throws AiServiceException {
        byte[] body = json(Map.of("claim_id", claimId, "form", form));
        return cached("form|" + sha256(body), () -> postJson("/extract/form", body));
    }

    public JsonNode extractDocument(String claimId, String attachmentId, String documentType, Path file)
            throws AiServiceException {
        byte[] content = read(file);
        String key = "document|" + claimId + "|" + attachmentId + "|" + documentType + "|" + sha256(content);
        return cached(key, () -> postMultipart("/extract/document", Map.of(
                "claim_id", claimId, "attachment_id", attachmentId, "document_type", documentType),
                attachmentId, content));
    }

    public JsonNode extractImage(String claimId, String attachmentId, Path file) throws AiServiceException {
        byte[] content = read(file);
        String key = "image|" + claimId + "|" + attachmentId + "|" + sha256(content);
        return cached(key, () -> postMultipart("/extract/image", Map.of(
                "claim_id", claimId, "attachment_id", attachmentId), attachmentId, content));
    }

    public JsonNode analyzeContract(String claimId, String contractId, JsonNode evidenceStore)
            throws AiServiceException {
        byte[] body = json(Map.of("claim_id", claimId, "contract_id", contractId,
                "evidence_store", evidenceStore));
        return cached("contract|" + sha256(body), () -> postJson("/analyze/contract", body));
    }

    // ---- transport ----------------------------------------------------------------------------

    @FunctionalInterface
    private interface Call {
        JsonNode run() throws AiServiceException;
    }

    private JsonNode cached(String key, Call call) throws AiServiceException {
        JsonNode hit = cache.get(key);
        if (hit != null) {
            return hit;
        }
        JsonNode answer = call.run();
        if (cacheable(answer) && cache.size() < CACHE_LIMIT) {
            cache.put(key, answer);
        }
        return answer;
    }

    static boolean cacheable(JsonNode answer) {
        for (JsonNode error : answer.path("errors")) {
            if (error.path("retryable").asBoolean(false)
                    || NOT_CACHEABLE.contains(error.path("code").asText())) {
                return false;
            }
        }
        return true;
    }

    private JsonNode postJson(String path, byte[] body) throws AiServiceException {
        return send(path, HttpRequest.newBuilder(uri(path))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofByteArray(body)));
    }

    private JsonNode postMultipart(String path, Map<String, String> fields, String fileName, byte[] content)
            throws AiServiceException {
        String boundary = "vericlaim-" + UUID.randomUUID();
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        fields.forEach((name, value) -> out.writeBytes(("--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"" + name + "\"\r\n\r\n"
                + value + "\r\n").getBytes(StandardCharsets.UTF_8)));
        out.writeBytes(("--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"file\"; filename=\"" + fileName + "\"\r\n"
                + "Content-Type: application/octet-stream\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        out.writeBytes(content);
        out.writeBytes(("\r\n--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
        return send(path, HttpRequest.newBuilder(uri(path))
                .header("Content-Type", "multipart/form-data; boundary=" + boundary)
                .POST(HttpRequest.BodyPublishers.ofByteArray(out.toByteArray())));
    }

    private URI uri(String path) throws AiServiceException {
        String base = baseUrl();
        if (base == null) {
            throw new AiServiceException("Service d'IA non configure.");
        }
        return URI.create(base + path);
    }

    private JsonNode send(String path, HttpRequest.Builder builder) throws AiServiceException {
        HttpRequest request = builder
                .timeout(Duration.ofMillis(properties.getAi().getVisionServiceTimeoutMs()))
                .header("Accept", "application/json")
                .build();
        HttpResponse<String> response;
        try {
            response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new AiServiceException("Appel au service d'IA interrompu.", e);
        } catch (IOException e) {
            String reason = e.getMessage() == null || e.getMessage().isBlank()
                    ? e.getClass().getSimpleName() : e.getMessage();
            log.warn("AI service {} unreachable: {}", path, reason);
            throw new AiServiceException("Service d'IA injoignable : " + reason, e);
        }
        if (response.statusCode() / 100 != 2) {
            throw new AiServiceException("Service d'IA en erreur HTTP " + response.statusCode()
                    + " sur " + path + errorDetail(response.body()));
        }
        try {
            JsonNode body = objectMapper.readTree(response.body());
            if (body == null || !body.isObject()) {
                throw new AiServiceException("Reponse du service d'IA illisible sur " + path + ".");
            }
            return body;
        } catch (IOException e) {
            throw new AiServiceException("Reponse du service d'IA illisible sur " + path + ".", e);
        }
    }

    private String errorDetail(String body) {
        try {
            JsonNode error = objectMapper.readTree(body).path("error");
            String code = error.path("code").asText("");
            String message = error.path("message").asText("");
            String detail = (code + " " + message).trim();
            return detail.isEmpty() ? "" : " (" + detail + ")";
        } catch (IOException e) {
            return "";
        }
    }

    private byte[] json(Object value) throws AiServiceException {
        try {
            return objectMapper.writeValueAsBytes(value);
        } catch (IOException e) {
            throw new AiServiceException("Requete vers le service d'IA impossible a serialiser.", e);
        }
    }

    private static byte[] read(Path file) throws AiServiceException {
        try {
            return Files.readAllBytes(file);
        } catch (IOException e) {
            throw new AiServiceException("Fichier illisible : " + file.getFileName(), e);
        }
    }

    static String sha256(byte[] content) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(content));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    /** Any failure to obtain an answer from the AI service. */
    public static class AiServiceException extends Exception {
        public AiServiceException(String message) {
            super(message);
        }

        public AiServiceException(String message, Throwable cause) {
            super(message, cause);
        }
    }
}
