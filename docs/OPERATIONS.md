# Operations

## Delivery guarantees

| Hop | Mechanism | Effect of a crash |
|---|---|---|
| Agent consumes and publishes | Kafka transaction covers output and input offset | The model may be called twice; one result commits |
| Coordinator consumes | Inbox keyed by `(source, event_id)` | Redelivery is ignored |
| Coordinator publishes | Outbox row written with the verdict | Event may be sent twice with the same `eventId` |

Consumers read committed data only. Retries are bounded, then the original bytes go to `<topic>.dlq` with the origin and
error type in headers. Alert on any growth there.

## Before production

- Three or more brokers, replication 3. The registrar sets `min.insync.replicas` to replication minus one.
- TLS and authentication on Kafka, Schema Registry, PostgreSQL and Phoenix. The compose file has none of these.
- One Kafka principal per agent, allowed to write only its own topic. `source` and `agentRole` are declared values;
  ACLs or signatures are what make them trustworthy. Two reviewers share `task.review`, so ACLs cannot tell them apart:
  use separate topics or signed events if they are not equally trusted.
- Only the registrar's principal may write to Schema Registry.
- Put user authentication in front of the APIs. The shared API key identifies a caller system, not a person.
- Phoenix traces contain prompts and responses. Decide on retention and masking before sending real data.
- Keep `INSTANCE_ID` different for each replica. Two workers with the same value will fence each other out.

## Changing a contract

1. Add `contracts/avro/<topic>.v<N>.avsc` and list it in `catalog.json`.
2. Add the version to `ReviewReader` (and to `APPROVALS` in `study/pilot.py`). Deploy readers.
3. Run the registrar.
4. Switch one writer with `REVIEW_SCHEMA_VERSION` and watch the shadow verdicts.
5. Switch the rest. Keep old adapters for as long as retained events can be replayed.

If meaning changes, raise `schemaVersion` even when the Avro shape is identical. The registry will not catch it.

## Useful queries

```sql
-- Where would a weaker coordinator have acted differently?
SELECT s.plan_event_id, s.mode, s.outcome AS shadow, a.outcome AS published, a.reasons
FROM verdict s JOIN verdict a ON a.plan_event_id = s.plan_event_id AND a.active
WHERE NOT s.active AND s.outcome <> a.outcome;

-- Unsent events
SELECT count(*), min(created_at) FROM outbox WHERE sent_at IS NULL;
```
