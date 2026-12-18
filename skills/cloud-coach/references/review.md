# Review guide

Use the matching topic and level. Accept equivalent explanations supported
by the evidence. Ask for a discriminating check before revealing the repair.

| Topic | 1 · Diagnose | 2 · Repair | 3 · Test alternatives |
|---|---|---|---|
| ports | Compare the listener with the endpoint. Keep the client port and route to 8080. Test through the Service. | Give each client port a distinct name and route both to the actual listener. Check both clients before retiring one port. | Check endpoints and direct responses by pod. Use the shared named target port so each pod resolves its own listener. |
| selectors | Restore the selector matching the pod, then confirm a ready endpoint and an HTTP response. | Match both the app and green track. Verify blue is absent. | Match each track separately. Confirm ready backends before switching and test each route against the expected API shape. |
| readiness | An old ready pod can still serve. Compare readiness path and handler, restore the working path or roll back, and check rollout and traffic. | Check the new revision's readiness events and dependency response. The old pod can remain available while the new one is unready. Restart count alone is insufficient. | Separate process liveness from whether requests can be served. Simulate dependency loss and recovery, watch restarts, endpoints and errors. Roll back on unexpected restarts or loss of healthy traffic. |
| eks | Distinguish the EC2 node role from the workload role. Check effective caller and object permissions. Require a denied control read too. | Verify cluster, namespace and service account association and actual caller before changing permissions. Test both workloads. | Compare caller identities and credential sources. Investigate node metadata access or another grant. Restrict unintended fallback and recheck both allowed and denied paths. |
| gke | Separate the node image pull from the workload principal's object read. Verify the principal, binding and denial details before proposing access. | Check the namespace in the federated principal. Scope access to the intended identity and test old and new identities separately. | Shared pools can treat matching identities alike. Review grants and compare effective permissions from each cluster. Consider distinct namespaces, cluster conditions or separate trust boundaries. |

A denial alone cannot identify the exact policy. Ask for synthetic evidence
only. An automated test pass says nothing about independent recall.

## Review schedule

Use the machine's local calendar. Independent answers advance from level
one through three and schedule reviews after 1, 3, 7, 14 and then 30 days.
A hinted success keeps the current level and schedules tomorrow. A miss
returns to level one tomorrow. Only one score per topic per day is possible.
Earlier attempts are practice. The optional GKE schedule remains separate
unless included. Keep the review file local and outside source control.

## Further reading

- [Kubernetes Services](https://kubernetes.io/docs/concepts/services-networking/service/)
- [Rolling updates](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)
- [EKS node image pulls](https://docs.aws.amazon.com/AmazonECR/latest/userguide/ECR_on_EKS.html)
- [EKS Pod Identity](https://docs.aws.amazon.com/eks/latest/userguide/pod-identities.html)
- [Workload Identity Federation for GKE](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/workload-identity)
