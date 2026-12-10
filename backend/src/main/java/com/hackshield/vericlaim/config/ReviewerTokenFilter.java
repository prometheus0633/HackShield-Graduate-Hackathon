package com.hackshield.vericlaim.config;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.OffsetDateTime;
import java.util.Base64;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * Guards the actions that change what others see: recording a reviewer's verdict, resetting the
 * counters, and writing evaluation artefacts to disk. Reading claims, running the pipeline and
 * running the evaluation without writing stay open, so the demonstration needs no login.
 *
 * <p>The caller presents the token in the {@code X-Reviewer-Token} header. It comes from
 * {@code VERICLAIM_REVIEWER_TOKEN} (kept in the local {@code .env}, never committed). When that is
 * blank, a random token is generated at startup and printed once in the log, so there is never a
 * default shared secret. This is one shared reviewer secret, not user accounts: enough to stop an
 * anonymous caller, and the README says so.
 */
@Component
public class ReviewerTokenFilter extends OncePerRequestFilter {

    public static final String HEADER = "X-Reviewer-Token";
    private static final Logger log = LoggerFactory.getLogger(ReviewerTokenFilter.class);

    private final byte[] token;

    public ReviewerTokenFilter(VeriClaimProperties properties) {
        String configured = properties.getSecurity().getReviewerToken();
        String value;
        if (configured == null || configured.isBlank()) {
            byte[] random = new byte[18];
            new SecureRandom().nextBytes(random);
            value = Base64.getUrlEncoder().withoutPadding().encodeToString(random);
            log.warn("No VERICLAIM_REVIEWER_TOKEN set. Reviewer token for this run: {}", value);
        } else {
            value = configured.trim();
            log.info("Reviewer actions require the configured VERICLAIM_REVIEWER_TOKEN.");
        }
        this.token = value.getBytes(StandardCharsets.UTF_8);
    }

    static boolean isProtected(HttpServletRequest request) {
        if (!"POST".equalsIgnoreCase(request.getMethod())) {
            return false;
        }
        String path = request.getRequestURI().substring(request.getContextPath().length());
        if (path.startsWith("/api/review/") || path.equals("/api/metrics/reset")) {
            return true;
        }
        // The controller writes artefacts unless told not to, so only an explicit "false" is open.
        return path.equals("/api/evaluation/run")
                && !"false".equalsIgnoreCase(request.getParameter("write_artefacts"));
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        if (!isProtected(request)) {
            chain.doFilter(request, response);
            return;
        }
        String presented = request.getHeader(HEADER);
        // Constant-time comparison, so response timing does not leak how much of a guess was right.
        if (presented != null
                && MessageDigest.isEqual(token, presented.trim().getBytes(StandardCharsets.UTF_8))) {
            chain.doFilter(request, response);
            return;
        }
        response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
        response.setContentType("application/json");
        response.setCharacterEncoding("UTF-8");
        response.getWriter().write(("{\"error_state\":\"invalid_input\",\"message\":\"Cette action "
                + "est reservee aux gestionnaires : jeton %s absent ou invalide.\",\"timestamp\":\"%s\"}")
                .formatted(HEADER, OffsetDateTime.now()));
    }
}
