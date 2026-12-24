package com.event.contract.coordinator;

import com.event.contract.coordination.CoordinationGate;
import com.event.contract.coordination.CoordinationMode;
import com.event.contract.kafka.KafkaErrorHandling;
import com.event.contract.outbox.OutboxRelay;
import com.event.contract.outbox.OutboxStore;
import com.event.contract.web.ApiKeyFilter;
import java.time.Clock;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.core.ProducerFactory;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.transaction.support.TransactionTemplate;

@Configuration
public class CoordinationConfig {
    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    @Bean
    CoordinationGate gate(@Value("${app.min-confidence}") double minConfidence,
            @Value("${app.risk-source}") String riskSource, @Value("${app.policy-source}") String policySource) {
        return new CoordinationGate(List.of("risk", "policy"), minConfidence,
                Map.of("risk", riskSource, "policy", policySource));
    }

    @Bean
    OutboxStore outboxStore(JdbcTemplate jdbc) {
        return new OutboxStore(jdbc);
    }

    @Bean
    OutboxRelay outboxRelay(OutboxStore store, KafkaTemplate<String, Object> kafka, TransactionTemplate tx) {
        return new OutboxRelay(store, kafka, tx);
    }

    @Bean
    CoordinationService coordinationService(JdbcTemplate jdbc, TransactionTemplate tx, OutboxStore outbox,
            CoordinationGate gate, Clock clock, @Value("${app.coordination-mode}") CoordinationMode mode,
            @Value("${app.review-timeout}") Duration timeout, @Value("${app.max-revisions}") int maxRevisions) {
        return new CoordinationService(jdbc, tx, outbox, gate,
                new CoordinationSettings(mode, timeout, maxRevisions), clock);
    }

    @Bean
    DefaultErrorHandler errorHandler(KafkaTemplate<String, Object> kafka, ProducerFactory<String, Object> factory) {
        return KafkaErrorHandling.deadLettering(kafka, factory);
    }

    @Bean
    ApiKeyFilter apiKeyFilter(@Value("${app.api-key}") String apiKey) {
        return new ApiKeyFilter(apiKey);
    }
}
