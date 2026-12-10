package com.hackshield.vericlaim.api;

import java.time.OffsetDateTime;
import java.util.NoSuchElementException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.ErrorResponse;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

/**
 * Error responses that say what went wrong without leaking internals.
 *
 * <p>A malformed body is reported as {@code invalid_input}, which is the same error state the intake
 * validator produces, so a client sees one vocabulary whether the file was rejected by the parser or
 * by the pipeline.
 */
@RestControllerAdvice
public class ApiExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(ApiExceptionHandler.class);

    public record ApiError(String errorState, String message, OffsetDateTime timestamp) {

        static ApiError of(String errorState, String message) {
            return new ApiError(errorState, message, OffsetDateTime.now());
        }
    }

    @ExceptionHandler(NoSuchElementException.class)
    public ResponseEntity<ApiError> notFound(NoSuchElementException e) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(ApiError.of("not_found", e.getMessage()));
    }

    @ExceptionHandler({HttpMessageNotReadableException.class, IllegalArgumentException.class})
    public ResponseEntity<ApiError> badRequest(Exception e) {
        return ResponseEntity.badRequest()
                .body(ApiError.of("invalid_input", "Dossier illisible ou champ invalide : " + e.getMessage()));
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiError> unexpected(Exception e) {
        // Spring's own client errors (unknown path, wrong method, unsupported media type...) carry
        // their status; reporting them as internal errors would blame the server for a bad request.
        if (e instanceof ErrorResponse clientError && clientError.getStatusCode().is4xxClientError()) {
            int status = clientError.getStatusCode().value();
            return ResponseEntity.status(status)
                    .body(ApiError.of(status == 404 ? "not_found" : "invalid_input",
                            clientError.getBody().getDetail()));
        }
        log.error("Unhandled error", e);
        return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                .body(ApiError.of("internal_error",
                        "Erreur interne lors du traitement : " + e.getClass().getSimpleName()));
    }
}
