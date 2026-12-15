# NIST SP 800-53 Rev. 5: control implementation matrix

This matrix covers the controls this repository implements or produces evidence for. Organizational controls (PL, PS, PE, AT) are out of scope for a code
repository. **Evidence** points to the file that implements the control, or to the CI artifact that proves it on every run
(`compliance-evidence-<sha>`, kept 400 days).

| Control | Requirement (summary) | Implementation | Evidence |
|---|---|---|---|
| **AC-2** Account management | Accounts are managed and reviewed | No local app accounts. AWS access is through IAM roles only. EKS access entries are managed in Terraform. | `infra/modules/eks-cluster/main.tf` |
| **AC-3** Access enforcement | Enforce approved authorizations | Ingest requires a bearer token (constant-time compare). The token is disabled (503) if not configured. | `mda/api/main.py`, `tests/test_api.py::test_ingest_requires_token` |
| **AC-6** Least privilege | Minimum necessary access | The API's IRSA role can only read `ais/*`, its own secret, and decrypt with the platform key. Containers run as UID 10001 with all capabilities dropped. | `infra/modules/eks-cluster/main.tf` (`data.aws_iam_policy_document.api`), `deploy/k8s/base/deployment.yaml` |
| **AC-8** System use notification | Warning banner | SSH banner on hosts | `ansible/roles/baseline/tasks/main.yml` |
| **AC-17** Remote access | Controlled remote access | SSH key-only, no root login, FIPS-approved ciphers. EKS endpoint is private unless `admin_cidrs` is set. | `ansible/roles/baseline/templates/sshd_hardening.conf.j2`, `infra/modules/eks-cluster` |
| **AU-2 / AU-3** Event logging, content | Log security-relevant events with who, what, when, where, outcome | JSON log per request (request id, method, path, status, client, duration). ETL batch and DQ-gate events. EKS audit logs. RDS connection logs. auditd rules. | `mda/log.py`, `mda/api/main.py`, `observability/splunk/` |
| **AU-6** Audit review and analysis | Review logs and alert on findings | Splunk saved searches for auth failures, DQ gate failures, 5xx spikes, and ZONE_ENTRY alerts | `observability/splunk/savedsearches.conf` |
| **AU-9** Protection of audit info | Protect logs from modification | CloudWatch log groups KMS-encrypted. Logs bucket versioned and TLS-only. | `infra/modules/network`, `infra/modules/data-platform` |
| **AU-11** Retention | Retain per policy | EKS and VPC flow logs 365 days, S3 access logs 400 days, CI evidence 400 days | Terraform, `.github/workflows/ci.yml` |
| **CA-7** Continuous monitoring | Ongoing assessment | Every push runs the full scanner suite and produces a hashed evidence bundle | `.github/workflows/ci.yml`, `compliance/build_evidence.py` |
| **CM-2** Baseline configuration | Documented, versioned baseline | All infrastructure in Terraform. All workloads in Kustomize. Hosts in Ansible. Changes go through pull requests. | `infra/`, `deploy/k8s/`, `ansible/` |
| **CM-3** Change control | Changes reviewed and approved | Prod deploy requires the GitHub `production` environment approval. Terraform plan is reviewed before apply. | `.github/workflows/release.yml` |
| **CM-6** Configuration settings | Secure settings enforced | Checkov policy gate on Terraform, K8s, and Dockerfile. Pod Security Admission `restricted`. Read-only root filesystem. | `.github/workflows/ci.yml`, `deploy/k8s/base/namespace.yaml` |
| **CM-7** Least functionality | Disable unneeded functions | Slim non-root image, no shell entrypoint. Unused services disabled on hosts. Default-deny NetworkPolicy. | `Dockerfile`, `ansible/`, `deploy/k8s/base/networkpolicy.yaml` |
| **CM-8** Component inventory | Inventory of components | SPDX SBOM of the image on every build | CI artifact `sbom.spdx.json` |
| **CP-9** System backup | Backups | RDS automated backups (7 days dev, 35 days prod) and final snapshot. S3 versioning. | `infra/modules/data-platform/main.tf` |
| **CP-10** Recovery | Recover to known state | Multi-AZ RDS in prod. Stateless API with PDB and HPA. Rebuild from IaC. Restore procedure in the runbook. | `infra/envs/prod`, `docs/runbook.md` |
| **IA-2** Identification and authentication | Unique identification | AWS IAM/OIDC for humans and CI. GitHub Actions uses OIDC, so there are no long-lived keys. | `.github/workflows/release.yml` |
| **IA-5** Authenticator management | Protect authenticators | RDS master password generated and rotated by RDS in Secrets Manager. App secrets are mounted as files and never in env, images, or git. Gitleaks gate. | `infra/modules/data-platform`, `mda/config.py`, `deploy/k8s/base/secretproviderclass.yaml` |
| **RA-5** Vulnerability scanning | Scan and remediate | pip-audit, npm audit, Trivy (blocks on fixable HIGH/CRITICAL), bandit | CI artifacts |
| **SA-11** Developer testing | Testing and analysis | 29 Python and 3 web tests, including a Postgres integration test. Coverage reported. | `tests/`, `web/src/format.test.js` |
| **SC-7** Boundary protection | Monitor and control boundaries | Isolated DB subnets with no internet route. S3 gateway endpoint. Security groups. Default-deny NetworkPolicy. Private EKS endpoint. | `infra/modules/network`, `deploy/k8s/base/networkpolicy.yaml` |
| **SC-8** Transmission confidentiality | Encrypt in transit | S3 bucket policies deny non-TLS. RDS `force_ssl`. HSTS header. | `infra/modules/data-platform/main.tf`, `mda/api/main.py` |
| **SC-12 / SC-13** Key management, crypto | Managed keys, approved crypto | One customer-managed KMS key with annual rotation, used for S3, RDS, EKS secrets, logs, and Glue | `infra/modules/kms` |
| **SC-28** Protection at rest | Encrypt stored data | All of the above under KMS. No secrets in etcd (CSI mounts, no K8s Secret objects). | `infra/`, `deploy/k8s/base/secretproviderclass.yaml` |
| **SI-2** Flaw remediation | Patch promptly | Image rebuilt with `apt-get upgrade`. Hosts get dnf-automatic security updates. Dependabot. | `Dockerfile`, `ansible/`, `.github/dependabot.yml` |
| **SI-4** System monitoring | Monitor for attacks and anomalies | Splunk alerts. VPC flow logs. EKS audit logs. RDS Enhanced Monitoring. | `observability/splunk/`, `infra/` |
| **SI-10** Information input validation | Validate inputs | Pydantic models with bounded sizes. Enum-validated query params. Ten data-quality rules with a reject-rate gate. | `mda/api/main.py`, `mda/pipeline/quality.py` |

Open and accepted risks: [`poam.md`](poam.md).
