package com.event.contract.coordinator;

import com.event.contract.Topics;
import java.nio.charset.StandardCharsets;
import org.apache.avro.generic.GenericRecord;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.common.header.Header;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
public class CoordinationListeners {
    private final CoordinationService service;

    public CoordinationListeners(CoordinationService service) {
        this.service = service;
    }

    @KafkaListener(topics = Topics.PLAN, groupId = "coordination-service.plan")
    public void plan(ConsumerRecord<String, GenericRecord> record) {
        Header trace = record.headers().lastHeader("traceparent");
        service.onPlan(key(record), record.value(),
                trace == null ? null : new String(trace.value(), StandardCharsets.UTF_8));
    }

    @KafkaListener(topics = Topics.REVIEW, groupId = "coordination-service.review")
    public void review(ConsumerRecord<String, GenericRecord> record) {
        service.onReview(key(record), record.value());
    }

    @Scheduled(fixedDelayString = "${app.deadline-sweep-ms:1000}")
    public void deadlines() {
        service.closeExpired();
    }

    private static String key(ConsumerRecord<String, GenericRecord> record) {
        if (record.key() == null || record.value() == null) {
            throw new IllegalArgumentException("Record needs a key and a value");
        }
        return record.key();
    }
}
