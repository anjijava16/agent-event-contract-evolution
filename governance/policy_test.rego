package authz_test

import data.authz
import rego.v1

test_granted if authz.allow with input as {"agent": "risk", "action": "tool.call", "resource": "get_guideline"}

# A reviewer that could read other reviews would no longer be independent.
test_reviewers_cannot_read_reviews if {
	some role in ["risk", "policy"]
	not authz.allow with input as {"agent": role, "action": "tool.call", "resource": "get_review_history"}
}

test_planner_cannot_publish_reviews if {
	not authz.allow with input as {"agent": "planner", "action": "event.publish", "resource": "task.review"}
}

test_nobody_can_publish_outcomes if {
	every name, _ in data.grants {
		not authz.allow with input as {"agent": name, "action": "event.publish", "resource": "task.outcome"}
	}
}

test_unknown_agent_is_denied if {
	d := authz.decision with input as {"agent": "ghost", "action": "tool.call", "resource": "get_guideline"}
	d == {"allow": false, "reason": "unknown agent"}
}

test_unknown_action_is_denied_with_a_reason if {
	d := authz.decision with input as {"agent": "risk", "action": "delete", "resource": "x"}
	d == {"allow": false, "reason": "risk may not delete x"}
}
