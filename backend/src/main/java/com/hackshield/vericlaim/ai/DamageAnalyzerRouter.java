package com.hackshield.vericlaim.ai;

import java.nio.file.Path;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Primary;
import org.springframework.stereotype.Component;

/**
 * Chooses the analyzer for each image and defines the degradation order.
 *
 * <p>Precedence: the team's AI service ({@code ai-service/}, its /extract/image endpoint) when
 * configured, then the older single-endpoint vision adapter when configured, then the built-in
 * geometry analyzer for vector illustrations. A remote analyzer that fails, or that has no model,
 * hands over to the next one that can read the file, and the fallback is logged. If nothing can
 * analyse the file, the exception propagates and the claim degrades to human review.
 */
@Component
@Primary
public class DamageAnalyzerRouter implements AiDamageAnalyzer {

    private static final Logger log = LoggerFactory.getLogger(DamageAnalyzerRouter.class);

    private final VisionServiceDamageAnalyzer visionService;
    private final HttpDamageAnalyzer remote;
    private final SvgGeometryDamageAnalyzer local;

    public DamageAnalyzerRouter(VisionServiceDamageAnalyzer visionService, HttpDamageAnalyzer remote,
                                SvgGeometryDamageAnalyzer local) {
        this.visionService = visionService;
        this.remote = remote;
        this.local = local;
    }

    @Override
    public String name() {
        StringBuilder chain = new StringBuilder();
        if (visionService.isAvailable()) {
            chain.append(visionService.name()).append(" -> ");
        }
        if (remote.isAvailable()) {
            chain.append(remote.name()).append(" -> ");
        }
        return chain.append(local.name()).toString();
    }

    @Override
    public boolean isAvailable() {
        return true;
    }

    @Override
    public boolean supports(Path image) {
        return visionService.supports(image) || remote.supports(image) || local.supports(image);
    }

    @Override
    public DamageAnalysis analyze(Path image) throws DamageAnalysisException {
        DamageAnalysisException visionFailure = null;
        if (visionService.supports(image)) {
            try {
                return visionService.analyze(image);
            } catch (DamageAnalysisException e) {
                visionFailure = e;
                log.warn("AI service could not analyse {}, trying the next analyzer: {}",
                        image.getFileName(), e.getMessage());
            }
        }
        if (remote.supports(image)) {
            try {
                return remote.analyze(image);
            } catch (DamageAnalysisException e) {
                if (!local.supports(image)) {
                    throw e;
                }
                log.warn("Vision service unavailable for {}, falling back to geometry analyzer: {}",
                        image.getFileName(), e.getMessage());
            }
        }
        if (local.supports(image)) {
            return local.analyze(image);
        }
        if (visionFailure != null) {
            throw visionFailure;
        }
        throw new DamageAnalysisException(
                "Aucun analyseur disponible pour " + image.getFileName()
                        + " (configurer vericlaim.ai.damage-analyzer-url pour les images raster).",
                false);
    }
}
