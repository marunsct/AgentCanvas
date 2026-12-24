# Business associate agreement (template)

**This is a template for counsel to start from, not legal advice and not an offer.** No business associate agreement
with the AgentCanvas maintainers exists today, and none is needed for the self-hosted software: it sends the
maintainers no data, so they never create, receive, keep or send your electronic protected health information (ePHI).

You may need one when:

- **the licensor runs AgentCanvas for you** (a hosted edition), or **gives support with access to your
  installation** (for example a support seat, `POST /v1/operator/orgs/{org_id}/support-access`). **OWNER:** decide
  whether either is offered with ePHI, and have counsel complete this template before it is;
- **you use a hosted service that a workflow sends ePHI to** (a model provider, an embedding model, trace export, a
  connector): that agreement is between you and the service, on its own terms. A deployment's
  [AI-system record](../../user-guide/publish.md#ai-system-record) lists those services.

Words in **OWNER:** brackets are for the licensor and counsel to fill in. The sections follow what 45 CFR
164.504(e) asks a business associate contract to contain.

---

**Business Associate Agreement** between **OWNER:** covered entity's legal name ("Covered Entity") and **OWNER:**
licensor's legal name ("Business Associate"), effective **OWNER:** date.

1. **Definitions.** Terms used here have the meanings given in 45 CFR Parts 160 and 164.
2. **Services.** Business Associate provides **OWNER:** the hosted AgentCanvas service, or support with access to
   Covered Entity's installation, as described in **OWNER:** the main agreement.
3. **Permitted uses and disclosures.** Business Associate uses or discloses ePHI only to provide the services, as
   required by law, or **OWNER:** for its proper management and administration, as 164.504(e)(4) allows.
4. **Safeguards.** Business Associate applies administrative, physical and technical safeguards that meet Subpart
   C of Part 164, including **OWNER:** for a hosted service, the [hardening checklist](../hardening.md) applied and
   evidenced by `python -m agentcanvas.doctor --security`, run content encrypted under the customer organisation's
   key, and reads recorded in the audit log.
5. **Reporting.** Business Associate reports to Covered Entity any use or disclosure not allowed here, any security
   incident and any breach of unsecured PHI, within **OWNER:** number of days of discovery, with what 164.410
   requires.
6. **Subcontractors.** Business Associate binds each subcontractor that handles ePHI to the same restrictions by a
   written agreement. Subcontractors are listed in **OWNER:** the [sub-processor list](sub-processors.md).
7. **Individuals' rights.** Business Associate makes ePHI available for access (164.524), amendment (164.526) and an
   accounting of disclosures (164.528) within **OWNER:** number of days of a request. (AgentCanvas's exports and
   audit log support this: `POST /v1/org/end-users/export`, `GET /v1/org/audit`.)
8. **Books and records.** Business Associate makes its practices, books and records about ePHI available to the
   Secretary of Health and Human Services.
9. **Term and termination.** **OWNER:** term. Covered Entity may end this agreement if Business Associate breaches a
   material term and does not cure it within **OWNER:** number of days.
10. **Return or destruction.** At the end, Business Associate returns or destroys all ePHI and keeps none, or, where
    that is not feasible, extends these protections to what is kept. (AgentCanvas: `POST /v1/org/export`, then
    `DELETE /v1/org`, which deletes the organisation after its grace period; backups age out after **OWNER:** the
    backup retention.)
11. **Governing law and signatures.** **OWNER.**
