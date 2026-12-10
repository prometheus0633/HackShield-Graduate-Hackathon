package com.hackshield.vericlaim.ai;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import java.io.ByteArrayOutputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.HexFormat;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Adapter for the team's Python AI service ({@code ai-service/}), image endpoint.
 *
 * <p>Contract ({@code ai-service/JAVA_HANDOFF.md}): {@code POST {base}/extract/image}, multipart with
 * {@code claim_id}, {@code attachment_id} and the binary {@code file}; the answer is an AgentResult
 * whose evidence with {@code attributes.evidence_type = "vehicle_damage"} carries the model's
 * observation: {@code damage_detected}, {@code damage_side}, {@code damaged_parts[{part, damage_type,
 * severity}]}, {@code image_quality} and {@code model_reported_confidence}.
 *
 * <p>Mapping rules, all conservative:
 * <ul>
 *   <li>no {@code vehicle_damage} evidence (no model configured, provider error) -> exception, so
 *       the router falls back to the geometry analyzer or the image degrades to human review;</li>
 *   <li>{@code damage_detected = null} or {@code image_quality = poor} -> exception: the model itself
 *       says it cannot assess the image, and that must not read as "no damage";</li>
 *   <li>{@code damage_detected = false} -> severity {@code none};</li>
 *   <li>{@code damage_detected = true} -> the most severe known part severity; if every part
 *       severity is unknown -> exception, rather than guessing a band;</li>
 *   <li>the service measures no damaged area, so the ratio is recorded as unknown (NaN), never 0.</li>
 * </ul>
 * The model's confidence is its own, uncalibrated figure; it is recorded as such.
 *
 * <p>Successful answers are cached by the SHA-256 of the image bytes: the evaluation and its
 * sensitivity sweep re-run the same images dozens of times, and a CPU-run model takes up to minutes
 * per image. Failures are not cached, so a service that comes back is used on the next claim.
 */
@Component
public class VisionServiceDamageAnalyzer implements AiDamageAnalyzer {

    private static final Logger log = LoggerFactory.getLogger(VisionServiceDamageAnalyzer.class);
    /** The service is stateless and echoes this back; claim context is not needed to describe an image. */
    static final String CLAIM_ID = "vericlaim-image";

    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;
    private final HttpClient httpClient;
    private final Map<String, DamageAnalysis> cache = new ConcurrentHashMap<>();
    private static final int CACHE_LIMIT = 1_000;

    public VisionServiceDamageAnalyzer(VeriClaimProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(5))
                .build();
    }

    private String baseUrl() {
        String url = properties.getAi().getVisionServiceUrl();
        if (url == null || url.isBlank()) {
            return null;
        }
        url = url.trim();
        return url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    @Override
    public String name() {
        String url = baseUrl();
        return "vision-service(" + (url == null ? "unconfigured" : url) + ")";
    }

    @Override
    public boolean isAvailable() {
        return baseUrl() != null;
    }

    @Override
    public boolean supports(Path image) {
        if (!isAvailable() || image == null) {
            return false;
        }
        String name = image.getFileName().toString().toLowerCase(Locale.ROOT);
        return name.endsWith(".jpg") || name.endsWith(".jpeg") || name.endsWith(".png")
                || name.endsWith(".webp") || name.endsWith(".svg");
    }

    @Override
    public DamageAnalysis analyze(Path image) throws DamageAnalysisException {
        if (!isAvailable()) {
            throw new DamageAnalysisException("Service d'IA non configure.", false);
        }
        String key = contentKey(image);
        DamageAnalysis cached = key == null ? null : cache.get(key);
        if (cached != null) {
            return cached;
        }
        String body;
        try {
            String boundary = "vericlaim-" + UUID.randomUUID();
            byte[] multipart = multipart(boundary, image);
            HttpRequest request = HttpRequest.newBuilder(URI.create(baseUrl() + "/extract/image"))
                    .timeout(Duration.ofMillis(properties.getAi().getVisionServiceTimeoutMs()))
                    .header("Content-Type", "multipart/form-data; boundary=" + boundary)
                    .header("Accept", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofByteArray(multipart))
                    .build();
            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() / 100 != 2) {
                throw new DamageAnalysisException("Service d'IA en erreur HTTP " + response.statusCode()
                        + errorDetail(response.body()), false);
            }
            body = response.body();
        } catch (DamageAnalysisException e) {
            throw e;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new DamageAnalysisException("Appel au service d'IA interrompu.", e);
        } catch (Exception e) {
            String reason = e.getMessage() == null || e.getMessage().isBlank()
                    ? e.getClass().getSimpleName() : e.getMessage();
            log.warn("AI service call failed for {}: {}", image.getFileName(), reason);
            throw new DamageAnalysisException("Service d'IA injoignable : " + reason, e);
        }
        DamageAnalysis analysis = interpret(body);
        if (key != null && cache.size() < CACHE_LIMIT) {
            cache.put(key, analysis);
        }
        return analysis;
    }

    private static String contentKey(Path image) {
        try {
            byte[] digest = java.security.MessageDigest.getInstance("SHA-256")
                    .digest(Files.readAllBytes(image));
            return HexFormat.of().formatHex(digest);
        } catch (Exception e) {
            return null;
        }
    }

    /** Turns an AgentResult body into a damage analysis, or explains why it cannot. */
    DamageAnalysis interpret(String body) throws DamageAnalysisException {
        JsonNode root;
        try {
            root = objectMapper.readTree(body);
        } catch (Exception e) {
            throw new DamageAnalysisException("Reponse du service d'IA illisible.", e);
        }
        JsonNode observation = null;
        for (JsonNode evidence : root.path("evidences")) {
            if ("vehicle_damage".equals(evidence.path("attributes").path("evidence_type").asText())) {
                observation = evidence.path("attributes");
                break;
            }
        }
        if (observation == null) {
            List<String> codes = new ArrayList<>();
            root.path("errors").forEach(error -> codes.add(error.path("code").asText()));
            throw new DamageAnalysisException("Le service d'IA n'a produit aucune observation visuelle"
                    + (codes.isEmpty() ? "." : " (" + String.join(", ", codes) + ")."), false);
        }
        String quality = observation.path("image_quality").asText("unknown");
        JsonNode detected = observation.path("damage_detected");
        if (detected.isNull() || detected.isMissingNode() || "poor".equals(quality)) {
            throw new DamageAnalysisException(
                    "Le modele declare ne pas pouvoir evaluer l'image (qualite : " + quality + ").", false);
        }
        String model = root.path("metrics").path("model").asText(null);
        model = model == null || model.isBlank() ? "vision-service" : "vision-service:" + model;
        double confidence = Math.max(0.0, Math.min(1.0,
                observation.path("model_reported_confidence").asDouble(0.5)));
        String side = observation.path("damage_side").asText("unknown");

        if (!detected.asBoolean()) {
            return new DamageAnalysis(sideLabel(side, "aucun dommage visible"), DamageSeverity.NONE,
                    Double.NaN, confidence, model);
        }
        DamageSeverity worst = DamageSeverity.UNKNOWN;
        List<String> parts = new ArrayList<>();
        for (JsonNode part : observation.path("damaged_parts")) {
            DamageSeverity severity = DamageSeverity.from(part.path("severity").asText(null));
            if (severity.magnitude() > worst.magnitude()) {
                worst = severity;
            }
            String name = part.path("part").asText("").replace('_', ' ').trim();
            if (!name.isEmpty() && !"unknown".equals(name)) {
                parts.add(name);
            }
        }
        if (!worst.isKnown()) {
            throw new DamageAnalysisException(
                    "Dommage signale par le modele sans severite exploitable.", false);
        }
        String zone = parts.isEmpty() ? "zone indeterminee" : String.join(", ", parts);
        return new DamageAnalysis(sideLabel(side, zone), worst, Double.NaN, confidence, model);
    }

    private static String sideLabel(String side, String zone) {
        return "unknown".equals(side) || side.isBlank() ? zone : zone + " (" + side + ")";
    }

    private String errorDetail(String body) {
        try {
            String message = objectMapper.readTree(body).path("error").path("message").asText("");
            return message.isBlank() ? "" : " : " + message;
        } catch (Exception e) {
            return "";
        }
    }

    private static byte[] multipart(String boundary, Path image) throws java.io.IOException {
        String fileName = image.getFileName().toString();
        String attachmentId = attachmentId(fileName);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        writeField(out, boundary, "claim_id", CLAIM_ID);
        writeField(out, boundary, "attachment_id", attachmentId);
        out.write(("--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"file\"; filename=\"" + attachmentId + "\"\r\n"
                + "Content-Type: application/octet-stream\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        out.write(Files.readAllBytes(image));
        out.write(("\r\n--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
        return out.toByteArray();
    }

    private static void writeField(ByteArrayOutputStream out, String boundary, String name, String value) {
        out.writeBytes(("--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"" + name + "\"\r\n\r\n"
                + value + "\r\n").getBytes(StandardCharsets.UTF_8));
    }

    /** The service accepts 1-128 ASCII letters, digits, dot, underscore or hyphen. */
    static String attachmentId(String fileName) {
        String cleaned = fileName.replaceAll("[^A-Za-z0-9._-]", "_");
        if (cleaned.isEmpty()) {
            cleaned = "image";
        }
        return cleaned.length() > 128 ? cleaned.substring(cleaned.length() - 128) : cleaned;
    }
}
