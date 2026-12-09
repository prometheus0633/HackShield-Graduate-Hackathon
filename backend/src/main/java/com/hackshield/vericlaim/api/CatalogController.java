package com.hackshield.vericlaim.api;

import com.hackshield.vericlaim.domain.Attachment;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.Policy;
import com.hackshield.vericlaim.domain.SourceType;
import com.hackshield.vericlaim.store.PolicyRepository;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.stream.Stream;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * Read-only reference data for the portal's claim form: the policy book, the organisers' synthetic
 * cases with their expected outcome, and the evidence files a submitted claim may attach.
 */
@RestController
@RequestMapping("/api/catalog")
@Tag(name = "Catalog", description = "Donnees de reference pour le formulaire de declaration")
public class CatalogController {

    private final PolicyRepository policies;
    private final SyntheticCaseRepository syntheticCases;

    public CatalogController(PolicyRepository policies, SyntheticCaseRepository syntheticCases) {
        this.policies = policies;
        this.syntheticCases = syntheticCases;
    }

    @GetMapping("/policies")
    @Operation(summary = "Contrats connus du portefeuille synthetique")
    public List<Policy> policies() {
        return policies.findAll();
    }

    public record SyntheticCase(ClaimSubmission claim, SyntheticCaseRepository.ExpectedResult expected) {
    }

    @GetMapping("/cases")
    @Operation(summary = "Cas synthetiques du kit, avec le resultat attendu par les organisateurs")
    public List<SyntheticCase> cases() {
        return syntheticCases.claims().stream()
                .map(claim -> new SyntheticCase(claim,
                        syntheticCases.findExpected(claim.claimId()).orElse(null)))
                .toList();
    }

    public record AttachmentOption(String path, String fileName, SourceType modality) {
    }

    /**
     * Files of the demonstration folder a submitted claim can reference. Paths are given relative to
     * the folder submitted claims resolve against, exactly as the synthetic cases write them.
     */
    @GetMapping("/attachments")
    @Operation(summary = "Pieces disponibles pour un dossier soumis depuis le portail")
    public List<AttachmentOption> attachments() throws IOException {
        Path base = syntheticCases.syntheticDir();
        Path folder = syntheticCases.sampleClaimDir();
        if (!Files.isDirectory(folder)) {
            return List.of();
        }
        try (Stream<Path> files = Files.list(folder)) {
            return files.filter(Files::isRegularFile)
                    .sorted(Comparator.comparing(path -> path.getFileName().toString()))
                    .map(path -> base.relativize(path).toString().replace('\\', '/'))
                    .map(relative -> new Attachment(null, relative))
                    .filter(Attachment::isSupported)
                    .map(a -> new AttachmentOption(a.path(), a.fileName(), a.inferredModality()))
                    .toList();
        }
    }
}
