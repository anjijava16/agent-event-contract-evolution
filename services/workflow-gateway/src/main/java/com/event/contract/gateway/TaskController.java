package com.event.contract.gateway;

import com.event.contract.AvroContracts;
import com.event.contract.Topics;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.apache.avro.generic.GenericData;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/tasks")
public class TaskController {
    public record SubmitTask(@NotBlank @Size(max = 4000) String goal,
            @Size(max = 50) Map<@Size(max = 100) String, @Size(max = 2000) String> context,
            @NotBlank @Size(max = 200) String submittedBy) {}

    public record Accepted(String taskId) {}

    private final KafkaTemplate<String, Object> kafka;

    public TaskController(KafkaTemplate<String, Object> kafka) {
        this.kafka = kafka;
    }

    /** Returns 202 only after the broker acknowledged the event. The key makes client retries safe. */
    @PostMapping
    public ResponseEntity<Accepted> submit(@RequestHeader("Idempotency-Key") String idempotencyKey,
            @RequestHeader(value = "traceparent", required = false) String traceparent,
            @Valid @RequestBody SubmitTask body) {
        String taskId = UUID.nameUUIDFromBytes(
                ("task|" + body.submittedBy() + "|" + idempotencyKey).getBytes(StandardCharsets.UTF_8)).toString();
        var event = new GenericData.Record(AvroContracts.schema("task.request.v1"));
        event.put("eventId", "request-" + taskId);
        event.put("source", "service://workflow-gateway");
        event.put("schemaVersion", 1);
        event.put("taskId", taskId);
        event.put("goal", body.goal());
        event.put("context", body.context() == null ? Map.of() : body.context());
        event.put("submittedBy", body.submittedBy());
        event.put("occurredAt", System.currentTimeMillis());
        var record = new ProducerRecord<String, Object>(Topics.REQUESTS, taskId, event);
        if (traceparent != null) {
            record.headers().add("traceparent", traceparent.getBytes(StandardCharsets.UTF_8));
        }
        try {
            kafka.send(record).get(30, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Interrupted", e);
        } catch (Exception e) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Event broker unavailable", e);
        }
        return ResponseEntity.accepted().body(new Accepted(taskId));
    }
}
