package com.hackshield.vericlaim.orchestration;

import com.hackshield.vericlaim.domain.Attachment;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.intake.ClaimIntakeValidator;
import com.hackshield.vericlaim.domain.CoverageDecision;
import com.hackshield.vericlaim.store.ClaimRepository;
import com.hackshield.vericlaim.store.HumanReview;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.NoSuchElementException;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Service;

/** Application service: resolves where a claim's files live, runs the pipeline, stores the result. */
@Service
public class ClaimService {

    private final ClaimOrchestrator orchestrator;
    private final ClaimRepository claimRepository;
    private final SyntheticCaseRepository syntheticCases;
    private final com.hackshield.vericlaim.store.ClaimJournal journal;
    /** Where each processed claim's files were resolved from, so its attachments can be served back. */
    private final Map<String, Path> claimRoots = new ConcurrentHashMap<>();

    public ClaimService(ClaimOrchestrator orchestrator, ClaimRepository claimRepository,
                        SyntheticCaseRepository syntheticCases,
                        com.hackshield.vericlaim.store.ClaimJournal journal) {
        this.journal = journal;
        this.orchestrator = orchestrator;
        this.claimRepository = claimRepository;
        this.syntheticCases = syntheticCases;
    }

    /** Processes a claim submitted over the API; attachment paths resolve against the synthetic data. */
    public ProcessedClaim submit(ClaimSubmission submission) {
        return submit(submission, syntheticCases.syntheticDir());
    }

    public ProcessedClaim submit(ClaimSubmission submission, Path claimRoot) {
        ProcessedClaim processed = store(submission, claimRoot);
        journal.recordSubmission(submission, claimRoot);
        return processed;
    }

    /** Rebuilds a journaled claim at startup: same pipeline, not journaled a second time. */
    public ProcessedClaim restore(ClaimSubmission submission, Path claimRoot) {
        return store(submission, claimRoot);
    }

    /** Restores a journaled review at startup. */
    public void restoreReview(HumanReview review) {
        claimRepository.saveReview(review);
    }

    private ProcessedClaim store(ClaimSubmission submission, Path claimRoot) {
        ProcessedClaim processed = orchestrator.process(submission, claimRoot);
        claimRepository.save(processed);
        if (processed.claimId() != null && claimRoot != null) {
            claimRoots.put(processed.claimId(), claimRoot);
        }
        return processed;
    }

    public ProcessedClaim runSyntheticCase(String claimId) {
        ClaimSubmission submission = syntheticCases.findClaim(claimId)
                .orElseThrow(() -> new NoSuchElementException("Cas synthetique inconnu : " + claimId));
        return submit(submission, syntheticCases.syntheticDir());
    }

    public List<ProcessedClaim> runAllSyntheticCases() {
        return syntheticCases.claims().stream()
                .map(claim -> submit(claim, syntheticCases.syntheticDir()))
                .toList();
    }

    /** Runs a case through the pipeline without storing it: for the evaluation's what-if sweeps. */
    public ProcessedClaim dryRun(ClaimSubmission submission, Path claimRoot) {
        return orchestrator.process(submission, claimRoot);
    }

    /** Runs the held-out cases of data/holdout-dataset. */
    public List<ProcessedClaim> runHoldoutCases() {
        return syntheticCases.holdoutClaims().stream()
                .map(claim -> submit(claim, syntheticCases.holdoutDir()))
                .toList();
    }

    public ProcessedClaim runSampleClaim() {
        ClaimSubmission submission = syntheticCases.sampleClaim()
                .orElseThrow(() -> new NoSuchElementException(
                        "Le dossier de demonstration data/sample-claim/claim.json est introuvable."));
        return submit(submission, syntheticCases.sampleClaimDir());
    }

    public Optional<ProcessedClaim> find(String claimId) {
        return claimRepository.find(claimId);
    }

    public List<ProcessedClaim> findAll() {
        return claimRepository.findAll();
    }

    /** Records a reviewer's verdict on a routed claim. */
    public HumanReview review(String claimId, CoverageDecision humanDecision, Integer approvedAmount,
                              String reviewer, String rationale) {
        ProcessedClaim processed = claimRepository.find(claimId)
                .orElseThrow(() -> new NoSuchElementException("Dossier inconnu : " + claimId));
        CoverageDecision machineDecision = processed.decision().decision();
        HumanReview review = new HumanReview(claimId, humanDecision, approvedAmount, reviewer,
                rationale, OffsetDateTime.now(), machineDecision,
                machineDecision == humanDecision);
        claimRepository.saveReview(review);
        journal.recordReview(review);
        return review;
    }

    public Optional<HumanReview> findReview(String claimId) {
        return claimRepository.findReview(claimId);
    }

    public List<HumanReview> findAllReviews() {
        return claimRepository.findAllReviews();
    }

    /**
     * The file behind attachment {@code index} of a processed claim, for display in the portal.
     * Only a path the claim itself declared is ever resolved, through the same root-confinement
     * check as intake, so a caller cannot name an arbitrary file.
     */
    public Optional<Path> attachmentFile(String claimId, int index) {
        Optional<ProcessedClaim> processed = claimRepository.find(claimId);
        Path root = claimRoots.get(claimId);
        if (processed.isEmpty() || root == null || processed.get().submission() == null) {
            return Optional.empty();
        }
        List<Attachment> attachments = processed.get().submission().attachments();
        if (attachments == null || index < 0 || index >= attachments.size()) {
            return Optional.empty();
        }
        Path resolved = ClaimIntakeValidator.resolve(root, attachments.get(index).path());
        if (resolved == null || !Files.isRegularFile(resolved)) {
            return Optional.empty();
        }
        return Optional.of(resolved);
    }
}
