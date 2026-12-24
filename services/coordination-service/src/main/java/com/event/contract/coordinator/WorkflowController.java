package com.event.contract.coordinator;

import java.util.List;
import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/workflows")
public class WorkflowController {
    public record WorkflowView(Map<String, Object> workflow, List<CoordinationService.StoredVerdict> verdicts) {}

    private final CoordinationService service;

    public WorkflowController(CoordinationService service) {
        this.service = service;
    }

    /** Current state plus the verdict of every configuration, active or shadow. */
    @GetMapping("/{taskId}")
    public ResponseEntity<WorkflowView> get(@PathVariable("taskId") String taskId) {
        List<Map<String, Object>> found = service.workflow(taskId);
        return found.isEmpty() ? ResponseEntity.notFound().build()
                : ResponseEntity.ok(new WorkflowView(found.get(0), service.verdicts(taskId)));
    }
}
