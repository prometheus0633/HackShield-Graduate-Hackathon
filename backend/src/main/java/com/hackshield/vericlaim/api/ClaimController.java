package com.hackshield.vericlaim.api;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.domain.ProcessingTrace;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.util.List;
import java.util.NoSuchElementException;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Claim intake and retrieval. Everything the review portal needs is reachable from here. */
@RestController
@RequestMapping("/api/claims")
@Tag(name = "Claims", description = "Soumission, decision, preuves et trace d'un dossier")
public class ClaimController {

    private final ClaimService claimService;

    public ClaimController(ClaimService claimService) {
        this.claimService = claimService;
    }

    @PostMapping
    @Operation(summary = "Soumet un dossier et execute la chaine complete")
    public ResponseEntity<ProcessedClaim> submit(@RequestBody ClaimSubmission submission) {
        return ResponseEntity.ok(claimService.submit(submission));
    }

    @GetMapping
    @Operation(summary = "Liste les dossiers traites par cette instance")
    public List<ClaimSummary> list() {
        return claimService.findAll().stream().map(ClaimSummary::of).toList();
    }

    @GetMapping("/{claimId}")
    @Operation(summary = "Renvoie le dossier complet : intake, preuves, decision et trace")
    public ProcessedClaim get(@PathVariable String claimId) {
        return claimService.find(claimId)
                .orElseThrow(() -> new NoSuchElementException("Dossier inconnu : " + claimId));
    }

    @GetMapping("/{claimId}/decision")
    @Operation(summary = "Renveie uniquement la decision")
    public ClaimDecision decision(@PathVariable String claimId) {
        return get(claimId).decision();
    }

    @GetMapping("/{claimId}/evidence-store")
    @Operation(summary = "Renvoie l'EvidenceStore, seule entree de l'arbitre")
    public EvidenceStore evidenceStore(@PathVariable String claimId) {
        return get(claimId).evidenceStore();
    }

    @GetMapping("/{claimId}/trace")
    @Operation(summary = "Renvoie la trace de traitement etape par etape")
    public ProcessingTrace trace(@PathVariable String claimId) {
        return get(claimId).decision().trace();
    }

    /**
     * Serves one of the claim's own attachments so the portal can show the evidence beside the
     * decision. Addressed by position in the claim, never by a path from the caller, and confined to
     * the data root. Served as an inert document: SVG scripts and active content cannot run.
     */
    @GetMapping("/{claimId}/attachments/{index}")
    @Operation(summary = "Renvoie la piece jointe n d'un dossier, pour affichage")
    public ResponseEntity<byte[]> attachment(@PathVariable String claimId, @PathVariable int index)
            throws IOException {
        Path file = claimService.attachmentFile(claimId, index)
                .orElseThrow(() -> new NoSuchElementException(
                        "Piece jointe introuvable : " + claimId + " #" + index));
        MediaType type = displayTypeOf(file);
        if (type == null) {
            throw new NoSuchElementException("Type de piece jointe non affichable : " + file.getFileName());
        }
        return ResponseEntity.ok()
                .contentType(type)
                .header("X-Content-Type-Options", "nosniff")
                .header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
                .header(HttpHeaders.CACHE_CONTROL, "no-store")
                .body(Files.readAllBytes(file));
    }

    private static MediaType displayTypeOf(Path file) {
        String name = file.getFileName().toString().toLowerCase(Locale.ROOT);
        if (name.endsWith(".svg")) {
            return MediaType.valueOf("image/svg+xml");
        }
        if (name.endsWith(".png")) {
            return MediaType.IMAGE_PNG;
        }
        if (name.endsWith(".jpg") || name.endsWith(".jpeg")) {
            return MediaType.IMAGE_JPEG;
        }
        if (name.endsWith(".webp")) {
            return MediaType.valueOf("image/webp");
        }
        if (name.endsWith(".pdf")) {
            return MediaType.APPLICATION_PDF;
        }
        if (name.endsWith(".txt") || name.endsWith(".md")) {
            return new MediaType("text", "plain", java.nio.charset.StandardCharsets.UTF_8);
        }
        return null;
    }

    @PostMapping("/synthetic/{claimId}/run")
    @Operation(summary = "Execute un cas synthetique fourni par le kit de depart")
    public ProcessedClaim runSynthetic(@PathVariable String claimId) {
        return claimService.runSyntheticCase(claimId);
    }

    @PostMapping("/synthetic/run-all")
    @Operation(summary = "Execute les quatre cas synthetiques")
    public List<ClaimSummary> runAllSynthetic() {
        return claimService.runAllSyntheticCases().stream().map(ClaimSummary::of).toList();
    }

    @PostMapping("/sample/run")
    @Operation(summary = "Execute le dossier de demonstration data/sample-claim")
    public ProcessedClaim runSample() {
        return claimService.runSampleClaim();
    }

    /** Compact row for the portal's list view. */
    public record ClaimSummary(
            String claimId,
            String decision,
            String route,
            double fraudScore,
            String fraudRisk,
            Integer eligibleAmountEur,
            double confidence,
            boolean needsHumanReview,
            int evidenceCount,
            int citationCount,
            List<String> errorStates,
            long latencyMs) {

        public static ClaimSummary of(ProcessedClaim claim) {
            ClaimDecision decision = claim.decision();
            return new ClaimSummary(
                    claim.claimId(),
                    decision.decision().value(),
                    decision.route().value(),
                    decision.fraudScore(),
                    decision.fraudRisk().value(),
                    decision.eligibleAmountEur(),
                    decision.confidence(),
                    decision.needsHumanReview(),
                    claim.evidenceStore().evidences().size(),
                    decision.citations().size(),
                    decision.errorStates(),
                    decision.trace() == null ? 0L : decision.trace().totalDurationMs());
        }
    }
}
