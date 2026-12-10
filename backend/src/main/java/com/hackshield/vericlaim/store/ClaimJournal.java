package com.hackshield.vericlaim.store;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Keeps processed claims and reviews across restarts, without a database.
 *
 * <p>Only the inputs are written: each submission (with the folder its files resolve against) and
 * each reviewer verdict, one JSON object per line. The pipeline is deterministic, so replaying the
 * submissions at startup rebuilds the same decisions, and the journal never holds a second copy of
 * the reasoning that could drift from the code. The directory is {@code vericlaim.store.dir}
 * ({@code backend/var} by default, git-ignored); {@code none} or blank turns persistence off, which
 * is how the test suite runs.
 */
@Component
public class ClaimJournal {

    private static final Logger log = LoggerFactory.getLogger(ClaimJournal.class);

    /** One journaled submission. */
    public record Entry(String claimRoot, ClaimSubmission submission) {
    }

    private final ObjectMapper objectMapper;
    private final Path dir;

    public ClaimJournal(VeriClaimProperties properties, ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
        String configured = properties.getStore().getDir();
        this.dir = configured == null || configured.isBlank() || "none".equalsIgnoreCase(configured.trim())
                ? null
                : Path.of(configured).toAbsolutePath().normalize();
    }

    public boolean enabled() {
        return dir != null;
    }

    public String location() {
        return dir == null ? "disabled" : dir.toString();
    }

    public synchronized void recordSubmission(ClaimSubmission submission, Path claimRoot) {
        append("claims.jsonl", new Entry(claimRoot == null ? null : claimRoot.toString(), submission));
    }

    public synchronized void recordReview(HumanReview review) {
        append("reviews.jsonl", review);
    }

    public synchronized List<Entry> submissions() {
        return read("claims.jsonl", Entry.class);
    }

    public synchronized List<HumanReview> reviews() {
        return read("reviews.jsonl", HumanReview.class);
    }

    private void append(String file, Object value) {
        if (dir == null) {
            return;
        }
        try {
            Files.createDirectories(dir);
            // Compact single-line JSON: the configured mapper indents, which would break the format.
            String line = objectMapper.copy()
                    .disable(com.fasterxml.jackson.databind.SerializationFeature.INDENT_OUTPUT)
                    .writeValueAsString(value) + System.lineSeparator();
            Files.writeString(dir.resolve(file), line, StandardCharsets.UTF_8,
                    StandardOpenOption.CREATE, StandardOpenOption.APPEND);
        } catch (IOException e) {
            // A failed write must not fail the claim: it is reported and the claim stays in memory.
            log.error("Could not journal to {}: {}", dir.resolve(file), e.toString());
        }
    }

    private <T> List<T> read(String file, Class<T> type) {
        List<T> values = new ArrayList<>();
        if (dir == null || !Files.isReadable(dir.resolve(file))) {
            return values;
        }
        try {
            int lineNumber = 0;
            for (String line : Files.readAllLines(dir.resolve(file), StandardCharsets.UTF_8)) {
                lineNumber++;
                if (line.isBlank()) {
                    continue;
                }
                try {
                    values.add(objectMapper.readValue(line, type));
                } catch (IOException e) {
                    // A torn last line (crash mid-write) or a hand edit: skip it, keep the rest.
                    log.warn("Skipping unreadable line {} of {}: {}", lineNumber, file, e.getMessage());
                }
            }
        } catch (IOException e) {
            log.error("Could not read {}: {}", dir.resolve(file), e.toString());
        }
        return values;
    }
}
