# What a lab run records and ends

A lab run (`awb lab run start`, `awb/tcp/labadmin.py`) records every create a session or a recipe sends through the key
service and deletes it at `awb lab run end`. This page is the table of the creates it knows, checked by
`tests/test_lab_creates_table.py`: a row here that the code does not hold fails the test and so does a case of the
test that has no row here. The shapes of the answers were read from the public API reference of T Cloud Public (TCP)
on 2026-12-02.

## The rules

- A create is a `POST` that answers 2xx and is no action (`action`, `delete`, `batch-delete`, `query` and the like), or
  a `PUT` or `PATCH` of a path that answered 404 before it (an OBS bucket or object, a resource made by its name).
- The id is read from the answer: `id`, `log_group_id` or `log_stream_id` for every service, `alarm_id` for CES,
  `topic_urn` and `subscription_urn` for SMN and `instance_id` for DCS, at the top level or under the one key of the
  answer. A list under one key (`{"instances": [{"id": ...}]}`) gives one record per row for the dedicated WAF and
  DCS only: a list answer of any other POST may be a query and a record would have the end delete what the run never
  made. The dedicated WAF answers on the endpoints `waf` and `premium-waf`; the rule holds for both and the end deletes
  through the endpoint the create used (ask 2026-12-04-tcp-s2z5-2). CCE answers the Kubernetes shape and the id is
  `metadata.uid`.
- A create that answers a job and no id (EVS `cloudvolumes`, an image made by `cloudimages/action`, a server create
  without `serverIds`) is recorded with its job. The end reads `GET /v1/{project_id}/jobs/{job_id}` and deletes what
  the job names. On a customer tenant and for a create sent with `keep=`, the end deletes nothing of a job: the
  leftover is listed as "not recorded".
- A server create (`POST /v1/{project_id}/cloudservers` or `/v1.1/...`) is recorded by each id of `serverIds` (the async answer with `job_id`) or by `server.id` (the server object), each with its own batch delete `POST /v1/{project_id}/cloudservers/delete` naming that id alone. A batch delete of the session takes a server off the record only when its body names the server; the same path with other ids leaves it live (ask 2026-12-02-tcp-j5sy-4).
- A delete of the session that answers a job (the batch delete of servers) proves nothing by itself. The key service reads each create it took off right after it: gone, it is removed; still there, it is "unproven" in `awb lab run status`, and the end reads it again, deletes it when it is still there and names it as failed if it survives.
- A security group rule is recorded with its group as its parent. A delete of the group that answers 2xx or 404
  takes its rules off the record, in this run and in the earlier runs of the project on the tenant: the platform
  deletes them with the group (run-20261103-134717-6bq3 of tcp-bytg listed two such rules live). A rule recorded
  before the parent was kept is read once and taken off on 404.
- `awb lab run status` reads a create listed live for more than a day once (GET through the key service with the
  run's login, at most 20 per status, each at most once a day) and sets it to removed when the read proves it gone
  (`removed_in` "status read"). A read that answers proves nothing and leaves the record live. A 404 proves gone
  only for a security group or a rule, or after the same read answered 200 at an earlier status (`read_ok`): the
  delete path of some kinds is no read route and answers 404 for a resource that is there, so such a create stays
  live and the end still deletes it.
- A Kubernetes object sent through the CCE endpoint with the header `X-Cluster-ID` is recorded by its name and deleted
  with the same header. The delete of its cluster by the session takes it off the record.
- The delete of a CCE node is asynchronous. The end sends the delete of a cluster only after the nodes and node pools
  of it the run made are gone, and the delete of a VPC, a subnet or a NAT gateway only after every cluster of the run is
  gone; a row that waits says so and the next end takes it (ask 2026-12-18-tcp-7zmx-2). A Kubernetes review call
  (`subjectaccessreviews`, `selfsubjectaccessreviews`, `tokenreviews`) makes nothing and is not recorded.
- CCE makes the elastic IP of a node itself, so the run never sees its create. Before its deletes the end reads the
  nodes of each CCE cluster, node or node pool of the run (`GET /api/v3/projects/{project_id}/clusters/{id}/nodes`,
  `status.publicIP`; a node pool by the annotation `kubernetes.io/node-pool.id`) and the EIPs of the project
  (`GET /v1/{project_id}/publicips`), records each EIP bound to one of those nodes as `vpc publicips` and deletes it
  like any create (not on a customer tenant). Only an EIP that was made after the run started (`create_time`): one
  that was there before and was bound to a node, one that a record of any run on the tenant names and one that a
  live row of RESOURCES.md lists stay, and so does one whose `create_time` cannot be read. An EIP still bound
  refuses its delete until its node is gone, so the end sends its delete last, after the node, and sends nothing
  while a cluster, node or node pool of the run is still there: the row is then listed as failed ("waits for its
  CCE node to go") and a later end takes it, as it does for the cluster. A node list or an EIP list that cannot be
  read leaves a row "not recorded" (`vpc publicips`, the path of the list) instead of a clean report; the row keeps
  the node addresses it knew and the next end reads the EIPs again by them.
- A KMS key is never deleted at once: the end schedules its deletion (`pending_days` 7, the shortest) and reads it
  with `describe-key`; a key in pending deletion (`key_state` 4) counts as gone. A schedule the session sends itself
  takes a key off the record only when its body names that key.
- A route added with `PUT /v1/{project_id}/routetables/{id}` to a table that is there is recorded as `vpc routes`; the
  end sends the same destinations as `del`. On a customer tenant a `PUT` outside OBS makes no record, as before.
- A create whose id the code cannot find (a 201 without a known id key, a job or an order of a collection no rule
  reads, a job that names nothing) is recorded as "not recorded": `awb lab run status` and the end list it as a
  leftover with its create path. It is never silent. The session deletes it itself; a 2xx delete below its path
  clears the record. When it was deleted in another run, `awb lab run clear N ID --run RUN` names it by the id it made
  (the run log shows the answer): a read of that resource must answer 404, then the record is removed. Nothing is
  deleted by a clear and a resource that is still there is refused. A Terraform record that is live or removed
  unproven (its resource deleted by its id outside Terraform) is cleared the same way by the id its state held (ask
  2026-12-15-tcp-bqxi-22).
- Some creates answer their id under a key of their own and no `id` (record sweep of 2026-12-22 over the public API
  reference): Auto Scaling (`scaling_group_id`, `scaling_configuration_id`, `scaling_policy_id`), DMS (`instance_id`),
  FunctionGraph (`func_urn`), DLI (`connection_id`, `elastic_resource_pool_name`, `job.job_id`, a database by the
  `database_name` of the request) and DeH (`dedicated_host_ids`, one record per host). Each key counts for its own
  collection alone. Any other 2xx `POST` whose answer holds a key named after its collection (`group_id` of `POST
  .../resource-groups`, `template_id` of `.../alarm-templates`, `host_group_id` of `.../host-group`) is recorded as
  "not recorded" and named at the end: the call made something, and no delete is guessed for it. An answer whose
  key holds a value the request itself sent is no create: `POST kms .../kms/describe-key` with a `key_id` reads
  that key, as `enable-key` and `disable-key` switch it.
- A `PUT` or `PATCH` below a platform id (`PUT rds /v3/{project_id}/instances/{id}/name`, `PUT ecs
  /v2.1/{project_id}/servers/{id}/metadata`) sets a part of the resource `{id}` and is never a create, even when the
  read before it answered 404 because the path is no read route: the run records the resource `{id}` as changed. The
  project id of a path is no such id, so a `PUT` to a free name below it stays a create. OBS and the grants of IAM
  keep their own rules. A `PUT` that ends in `action` or another word of a call that makes nothing is no create.
- The end settles a "not recorded" create before its deletes (dev ask 2026-12-09: such rows stayed in `awb owner
  status` for good). It reads the class list once with a GET of the same service: the create path (the dedicated WAF,
  a CCE cluster, an SMN topic, RDS), `/detail` for ECS servers and EVS volumes, `/v2/cloudimages` for an image job. An
  item is the run's only when it carries the tag `awb-project` of the project or the project code at the start of its
  name, was made inside the window of the run (its creation time, five minutes of clock slack) and no record of any
  run on the tenant, no kept bucket and no live row of RESOURCES.md names it. No item of the run: the row is closed as
  removed, "gone (no item of the run found)", and its note keeps the GET it relied on (the run log shows it). One
  item of the run: the row becomes its record and the end deletes it and proves it gone as usual. An item made in
  the window without the project mark (a colleague's cluster on the shared tenant), a marked item without a creation
  time or more items than rows: nothing is deleted and the row stays with the reason. A GET that fails, answers no
  list or a page of a longer list (`count`, `total` above the rows): the row stays. Not on a customer tenant, not for
  a create sent with `keep=` and not for the row of node EIPs. A row of an earlier run is settled by its next `awb
  lab run end`.
- The Workbench's own resources are never an item of a run: the SMN topic `notify_topic` of keys.conf (`awb-alerts`,
  the owner's mail) is skipped in the class list and never deleted, and the note of a row it settles names it "not
  the run's (Workbench topic)" (tcp-bj3o).
- A Kubernetes object whose answer names no usable name is "not recorded" and keeps the cluster it was sent to
  (`X-Cluster-ID`). The object lives inside its cluster, so after its deletes the end reads the clusters of the
  project once (`GET /api/v3/projects/{project_id}/clusters`): a row whose cluster the full list does not hold, or
  whose cluster answers 404, is closed as "gone (its CCE cluster is gone)" with that read. A row recorded before
  2026-12-02 kept no cluster: it is closed only when every cluster of the list was made after the object, else it
  stays as "the cluster of the object is not known" (tcp-xjg4). Nothing inside a cluster is read or deleted for it.
- A POST that acts on a resource that is there (a segment `action`, `actions` or `operation`, as in `POST rds
  /v3/{project_id}/instances/{id}/action/startup`, or `startup`, `restart`, `resize` and the like right below a
  resource id) is no create. The run records it as an action, one row per path, and the end lists it as "an action of
  the run, no resource of its own", never as a leftover. A "not recorded" row of such a call from before this rule
  becomes an action at the next end.

## The end

The end deletes newest first, in up to six passes with a pause while a delete fails, so a resource goes before the
one it lives in (the last column). After each delete that answers 2xx the end reads the resource again: only a 404
(or an empty list for a v2 alarm, a table without the routes) counts as removed. A resource that still answers is
listed as "still there after delete" and a second `awb lab run end` takes it up; a CCE cluster needs minutes, so its
first end usually lists it and the network under it. After the delete of an RDS instance the end reads the RDS
recycle bin of its project once: an instance there is reported as "in the RDS recycle bin until DATE" and never as
removed or live (B-119).

A PUT, PATCH or tag call (`POST .../cloudservers/{id}/tags/action`) on a resource that was there before the run is
no create (dev ask 2026-12-05-tcp-qg4v-1). The run records it as changed, one row per resource, and the end never
deletes it: it reports "changed N (not removed by the end, existed before)" after created, removed, failed and kept.
A change of a resource the run made is not listed, since the end removes that resource itself.

Before the delete of a route table of the run the end disassociates its subnets (not on a customer tenant). On a
customer tenant a server delete keeps its elastic IP and its data disks.

WORM on OBS (ask 2026-12-15-tcp-bqxi-9): a lab call reads `GET /{bucket}?object-lock` and `GET /{bucket}/{key}?retention`
on any bucket the fence lets it reach, and sends `PUT /{bucket}?object-lock` with an `ObjectLockConfiguration` body
(`ObjectLockEnabled`, `Rule/DefaultRetention/Mode`, `Days`) only to a bucket this run made; `?retention` with another
method is refused. A bucket whose create carried `x-obs-bucket-object-lock-enabled: true` or that took such a PUT is
noted as WORM. Its end deletes every object version and delete marker by its version id (WORM keeps versioning on, so
a plain delete only adds a marker). OBS refuses the delete of a version under retention until its date: that object
and its bucket are listed as left with the date ("under WORM retention until DATE: ... the owner deletes it after
it"), the end neither loops on them nor fails for them. A bucket a call of the run made stays such a bucket after a
Terraform import adopts its record (ask 2026-12-15-tcp-bqxi-23, the record keeps `origin: call`): PUT `?object-lock`
and the objects of a probe pass on it, and the end empties it by version whether `terraform destroy` left it, a
state-rm took it out of the state or it was imported again after the lock. A bucket Terraform made from the start
keeps the refusal of PUT `?object-lock`.

## The table

| Service | Create | Id field | Recorded | Delete at the end and its place in the order |
| --- | --- | --- | --- | --- |
| ECS | `POST ecs /v1/{project_id}/cloudservers` | `serverIds` | yes | `POST /v1/{project_id}/cloudservers/delete`; with its disks and its elastic IP |
| ECS | `POST ecs /v2.1/{project_id}/servers` | `server.id` | yes | `DELETE /v2.1/{project_id}/servers/{id}`; newest first |
| EVS | `POST evs /v2/{project_id}/volumes` | `volume.id` | yes | `DELETE /v2/{project_id}/volumes/{id}`; after the server that holds it |
| IMS | `POST ims /v2/images` | `id` | yes | `DELETE /v2/images/{id}`; newest first |
| VPC | `POST vpc /v1/{project_id}/vpcs` | `vpc.id` | yes | `DELETE /v1/{project_id}/vpcs/{id}`; last, after everything in it |
| VPC subnet | `POST vpc /v1/{project_id}/subnets` | `subnet.id, subnet.vpc_id` | yes | `DELETE /v1/{project_id}/vpcs/{id}/subnets/{id}`; before its VPC |
| VPC route table | `POST vpc /v1/{project_id}/routetables` | `routetable.id` | yes | `DELETE /v1/{project_id}/routetables/{id}`; its subnets are disassociated first |
| VPC peering | `POST vpc /v2.0/vpc/peerings` | `peering.id` | yes | `DELETE /v2.0/vpc/peerings/{id}`; before its VPCs |
| NAT gateway | `POST nat /v2/{project_id}/nat_gateways` | `nat_gateway.id` | yes | `DELETE /v2/{project_id}/nat_gateways/{id}`; after its rules |
| NAT gateway rule | `POST nat /v2/{project_id}/snat_rules` | `snat_rule.id` | yes | `DELETE /v2/{project_id}/snat_rules/{id}`; before its gateway |
| EIP | `POST vpc /v1/{project_id}/publicips` | `publicip.id` | yes | `DELETE /v1/{project_id}/publicips/{id}`; after what it is bound to |
| Security group | `POST vpc /v1/{project_id}/security-groups` | `security_group.id` | yes | `DELETE /v1/{project_id}/security-groups/{id}`; after its servers |
| ELB | `POST elb /v3/{project_id}/elb/loadbalancers` | `loadbalancer.id` | yes | `DELETE /v3/{project_id}/elb/loadbalancers/{id}`; after listeners and pools |
| ELB listener | `POST elb /v3/{project_id}/elb/listeners` | `listener.id` | yes | `DELETE /v3/{project_id}/elb/listeners/{id}`; before its ELB |
| ELB member | `POST elb /v3/{project_id}/elb/pools/{id}/members` | `member.id` | yes | `DELETE /v3/{project_id}/elb/pools/{id}/members/{id}`; before its pool |
| WAF domain | `POST waf /v1/{project_id}/waf/instance` | `id` | yes | `DELETE /v1/{project_id}/waf/instance/{id}`; newest first |
| WAF dedicated instance | `POST waf /v1/{project_id}/premium-waf/instance` | `instances[].id` | yes | `DELETE /v1/{project_id}/premium-waf/instance/{id}`; after its domains |
| WAF dedicated instance (premium-waf endpoint) | `POST premium-waf /v1/{project_id}/premium-waf/instance` | `instances[].id` | yes | `DELETE /v1/{project_id}/premium-waf/instance/{id}`; after its domains |
| WAF dedicated domain | `POST waf /v1/{project_id}/premium-waf/host` | `id` | yes | `DELETE /v1/{project_id}/premium-waf/host/{id}`; before its instance |
| CCE cluster | `POST cce /api/v3/projects/{project_id}/clusters` | `metadata.uid` | yes | `DELETE /api/v3/projects/{project_id}/clusters/{id}`; after its nodes and objects; delete_evs, delete_eni, delete_net, delete_obs, delete_sfs, delete_efs = true |
| CCE node | `POST cce /api/v3/projects/{project_id}/clusters/{id}/nodes` | `metadata.uid` | yes | `DELETE /api/v3/projects/{project_id}/clusters/{id}/nodes/{id}`; before its cluster |
| CCE node pool | `POST cce /api/v3/projects/{project_id}/clusters/{id}/nodepools` | `metadata.uid` | yes | `DELETE /api/v3/projects/{project_id}/clusters/{id}/nodepools/{id}`; before its cluster |
| RDS | `POST rds /v3/{project_id}/instances` | `instance.id` | yes | `DELETE /v3/{project_id}/instances/{id}`; before its subnet |
| LTS group | `POST lts /v2/{project_id}/groups` | `log_group_id` | yes | `DELETE /v2/{project_id}/groups/{id}`; after its streams |
| LTS stream | `POST lts /v2/{project_id}/groups/{id}/streams` | `log_stream_id` | yes | `DELETE /v2/{project_id}/groups/{id}/streams/{id}`; before its group |
| SMN topic | `POST smn /v2/{project_id}/notifications/topics` | `topic_urn` | yes | `DELETE /v2/{project_id}/notifications/topics/{topic_urn}`; after its subscriptions |
| SMN subscription | `POST smn /v2/{project_id}/notifications/topics/{topic_urn}/subscriptions` | `subscription_urn` | yes | `DELETE /v2/{project_id}/notifications/subscriptions/{topic_urn}:dddddddddddddddddddddddddddddddd`; before its topic |
| CES alarm (v2) | `POST ces /v2/{project_id}/alarms` | `alarm_id` | yes | `POST /v2/{project_id}/alarms/batch-delete`; newest first; read back from the alarm list |
| CES alarm (V1.0) | `POST ces /V1.0/{project_id}/alarms` | `alarm_id` | yes | `DELETE /V1.0/{project_id}/alarms/{alarm_id}`; newest first |
| DNS zone | `POST dns /v2/zones` | `id` | yes | `DELETE /v2/zones/{project_id}`; after its record sets |
| DNS record set | `POST dns /v2/zones/{id}/recordsets` | `id` | yes | `DELETE /v2/zones/{id}/recordsets/{id}`; before its zone |
| DCS (v2) | `POST dcs /v2/{project_id}/instances` | `instances[].instance_id` | yes | `DELETE /v2/{project_id}/instances/{id}`; before its subnet |
| DCS (v1.0) | `POST dcs /v1.0/{project_id}/instances` | `instance_id` | yes | `DELETE /v1.0/{project_id}/instances/{id}`; before its subnet |
| KMS key | `POST kms /v1.0/{project_id}/kms/create-key` | `key_info.key_id` | yes | `POST /v1.0/{project_id}/kms/schedule-key-deletion`; pending deletion of 7 days, which counts as gone; read back by describe-key |
| MRS cluster | `POST mrs /v2/{project_id}/clusters` | `cluster_id` | yes | `DELETE /v1.1/{project_id}/clusters/{id}`; after its jobs |
| MRS cluster (v1.1) | `POST mrs /v1.1/{project_id}/run-job-flow` | `cluster_id` | yes | `DELETE /v1.1/{project_id}/clusters/{id}`; after its jobs |
| DDS | `POST dds /v3/{project_id}/instances` | `id` | yes | `DELETE /v3/{project_id}/instances/{id}`; before its subnet |
| DLI queue | `POST dli /v1.0/{project_id}/queues` | `queue_name` | yes | `DELETE /v1.0/{project_id}/queues/lr_queue`; newest first |
| AS group | `POST as /autoscaling-api/v1/{project_id}/scaling_group` | `scaling_group_id` | yes | `DELETE /autoscaling-api/v1/{project_id}/scaling_group/{id}`; after its policies |
| AS configuration | `POST as /autoscaling-api/v1/{project_id}/scaling_configuration` | `scaling_configuration_id` | yes | `DELETE /autoscaling-api/v1/{project_id}/scaling_configuration/{id}`; after the group that uses it |
| AS policy | `POST as /autoscaling-api/v1/{project_id}/scaling_policy` | `scaling_policy_id` | yes | `DELETE /autoscaling-api/v1/{project_id}/scaling_policy/{id}`; before its group |
| AS policy (v2) | `POST as /autoscaling-api/v2/{project_id}/scaling_policy` | `scaling_policy_id` | yes | `DELETE /autoscaling-api/v1/{project_id}/scaling_policy/{id}`; v1 holds the only delete |
| DMS instance | `POST dms /v2/{project_id}/instances` | `instance_id` | yes | `DELETE /v2/{project_id}/instances/{id}`; before its subnet |
| DMS instance (engine path) | `POST dms /v2/kafka/{project_id}/instances` | `instance_id` | yes | `DELETE /v2/{project_id}/instances/{id}`; also `/v2/{project_id}/rocketmq/instances` |
| FunctionGraph function | `POST functiongraph /v2/{project_id}/fgs/functions` | `func_urn` | yes | `DELETE /v2/{project_id}/fgs/functions/{func_urn}`; newest first |
| DLI enhanced connection | `POST dli /v2.0/{project_id}/datasource/enhanced-connections` | `connection_id` | yes | `DELETE /v2.0/{project_id}/datasource/enhanced-connections/{id}`; before its queue |
| DLI elastic resource pool | `POST dli /v3/{project_id}/elastic-resource-pools` | `elastic_resource_pool_name` | yes | `DELETE /v3/{project_id}/elastic-resource-pools/{name}`; after its queues |
| DLI database | `POST dli /v1.0/{project_id}/databases` | `database_name of the request` | yes | `DELETE /v1.0/{project_id}/databases/{name}`; the answer names nothing, the request does |
| DLI Flink job | `POST dli /v1.0/{project_id}/streaming/flink-jobs` | `job.job_id` | yes | `DELETE /v1.0/{project_id}/streaming/jobs/{id}`; also `streaming/sql-jobs` |
| DeH host | `POST deh /v1.0/{project_id}/dedicated-hosts` | `dedicated_host_ids` | yes | `DELETE /v1.0/{project_id}/dedicated-hosts/{id}`; one record per host, after its servers |
| ECS (job answer alone) | `POST ecs /v1/{project_id}/cloudservers` | `job_id, then entities.sub_jobs[].entities.server_id of the job` | yes | `POST /v1/{project_id}/cloudservers/delete`; read from the job at the end |
| EVS | `POST evs /v2/{project_id}/cloudvolumes` | `job_id, then entities.volume_id of the job` | yes | `DELETE /v2/{project_id}/cloudvolumes/{id}`; read from the job at the end |
| IMS (image from a server or a file) | `POST ims /v2/cloudimages/action` | `job_id, then entities.image_id of the job` | yes | `DELETE /v2/images/{id}`; read from the job at the end |
| OBS bucket | `PUT obs /{bucket}` (the path answered 404 before) | the bucket name | yes | `DELETE /{bucket}`; after its objects and its open multipart uploads |
| OBS object | `PUT obs /{bucket}/{key}` (the path answered 404 before) | the object key | yes | `DELETE /{bucket}/{key}`; before its bucket |
| CCE Kubernetes object | `POST cce /api/v1/namespaces/{ns}/{kind}` or `/apis/{group}/{version}/namespaces/{ns}/{kind}` with the header `X-Cluster-ID` | `metadata.name` | yes | `DELETE {create path}/{name}` with the same header; before the nodes and the cluster |
| VPC route in a table that is there | `PUT vpc /v1/{project_id}/routetables/{id}` with `routes.add` | the destinations | yes (not on a customer tenant) | `PUT` of the same path with `routes.del`; read back from the table |

## Enterprise projects and their grants (domain token)

On a lab tenant only, never a customer tenant (dev ask 2026-12-10-tcp-bqxi-12, the owner's word of 2026-12-10), a
call with `scope="domain"` may send these writes with the domain token of the admin login (`awb/tcp/labdomain.py`);
nothing else of eps or of these IAM paths goes out.

| Call | Recorded as | At the end |
| --- | --- | --- |
| `POST eps /v1.0/enterprise-projects` (the name carries the project code) | eps enterprise-projects | `POST eps /v1.0/enterprise-projects/{id}/action` disable; the disabled project is kept by the owner's word of 2026-12-10 |
| `POST eps /v1.0/enterprise-projects/{id}/action` `{"action": "disable"}`, a project of the run only | an action | |
| `POST eps /v1.0/enterprise-projects/{id}/resources-migrate`, into a project of the run or back into 0, only resources the run made (at most 20) | a move | the end deletes the resources as before (the owner's word of 2026-12-16, ask 2026-12-14-tcp-bqxi-16) |
| `PUT iam /v3.0/OS-PERMISSION/subjects/agency/scopes/enterprise-project/role-assignments`, agencies and projects of the run, 1 to 10 rows | iam agency-enterprise-project-roles, one per row | `DELETE` of the same path with that row; gone when `GET /v3.0/OS-PERMISSION/role-assignments` lists it no more |
| `PUT iam /v3.0/OS-PERMISSION/enterprise-projects/{ep}/groups/{group}/roles/{role}` (the probe), a group and a project of the run | iam group-enterprise-project-roles | `DELETE` of the same path; gone as above |

A grant never names an administrator role (Tenant Administrator, Security Administrator, Agent Operator, Full
Access or a role whose name starts with "IAM "): the key service reads the role by its id first and refuses one it
cannot read. A `DELETE` of the same assignment by the session closes its record.

## Terraform

`awb lab run terraform apply DIR` (`awb/labterraform.py`, `awb/tcp/labtf.py`) reports the state after an apply, and
the key service records each managed resource as a create of the run with the REST delete of its type, so the end
deletes what a `terraform destroy` left and proves it gone with a read like every other create. A plan that makes a
type outside this table is refused before the apply; development adds the type here and in `labtf.TF_DELETES` first.

| Terraform type | Recorded as | Delete at the end |
| --- | --- | --- |
| `opentelekomcloud_vpc_v1` | terraform vpc vpcs | `DELETE vpc /v1/{project_id}/vpcs/{id}` |
| `opentelekomcloud_vpc_subnet_v1` | terraform vpc subnets | `DELETE vpc /v1/{project_id}/vpcs/{vpc_id}/subnets/{id}` |
| `opentelekomcloud_networking_secgroup_v2` | terraform vpc security-groups | `DELETE vpc /v1/{project_id}/security-groups/{id}` |
| `opentelekomcloud_networking_secgroup_rule_v2` | terraform vpc security-group-rules | `DELETE vpc /v1/{project_id}/security-group-rules/{id}` |
| `opentelekomcloud_vpc_eip_v1` | terraform vpc publicips | `DELETE vpc /v1/{project_id}/publicips/{id}` |
| `opentelekomcloud_vpc_route_table_v1` | terraform vpc routetables | `DELETE vpc /v1/{project_id}/routetables/{id}` |
| `opentelekomcloud_vpc_peering_connection_v2` | terraform vpc peerings | `DELETE vpc /v2.0/vpc/peerings/{id}` |
| `opentelekomcloud_nat_gateway_v2` | terraform nat nat_gateways | `DELETE nat /v2/{project_id}/nat_gateways/{id}` |
| `opentelekomcloud_nat_snat_rule_v2` | terraform nat snat_rules | `DELETE nat /v2/{project_id}/snat_rules/{id}` |
| `opentelekomcloud_compute_instance_v2` | terraform ecs servers | `DELETE ecs /v2.1/{project_id}/servers/{id}` |
| `opentelekomcloud_ecs_instance_v1` | terraform ecs cloudservers | `POST ecs /v1/{project_id}/cloudservers/delete` with its disks and elastic IP |
| `opentelekomcloud_blockstorage_volume_v2`, `opentelekomcloud_evs_volume_v3` | terraform evs volumes | `DELETE evs /v2/{project_id}/volumes/{id}` |
| `opentelekomcloud_lb_loadbalancer_v3` | terraform elb loadbalancers | `DELETE elb /v3/{project_id}/elb/loadbalancers/{id}` |
| `opentelekomcloud_lb_listener_v3` | terraform elb listeners | `DELETE elb /v3/{project_id}/elb/listeners/{id}` |
| `opentelekomcloud_lb_pool_v3` | terraform elb pools | `DELETE elb /v3/{project_id}/elb/pools/{id}` |
| `opentelekomcloud_lb_member_v3` | terraform elb members | `DELETE elb /v3/{project_id}/elb/pools/{pool_id}/members/{id}` |
| `opentelekomcloud_lb_monitor_v3` | terraform elb healthmonitors | `DELETE elb /v3/{project_id}/elb/healthmonitors/{id}` |
| `opentelekomcloud_lb_policy_v3` | terraform elb l7policies | `DELETE elb /v3/{project_id}/elb/l7policies/{id}` |
| `opentelekomcloud_lb_rule_v3` | terraform elb l7rules | `DELETE elb /v3/{project_id}/elb/l7policies/{policy_id}/rules/{id}` |
| `opentelekomcloud_lb_ipgroup_v3` | terraform elb ipgroups | `DELETE elb /v3/{project_id}/elb/ipgroups/{id}`; gone when `GET` of the same path answers 404 (ELB API reference, IP address group) |
| `opentelekomcloud_obs_bucket` | terraform obs bucket | `DELETE obs /{bucket}` |
| `opentelekomcloud_obs_bucket_object` | terraform obs object | `DELETE obs /{bucket}/{key}` |
| `opentelekomcloud_dns_zone_v2` | terraform dns zones | `DELETE dns /v2/zones/{id}` |
| `opentelekomcloud_lts_group_v2` | terraform lts groups | `DELETE lts /v2/{project_id}/groups/{id}` |
| `opentelekomcloud_smn_topic_v2` | terraform smn topics | `DELETE smn /v2/{project_id}/notifications/topics/{id}` |
| `opentelekomcloud_er_instance_v3` | terraform er instances | `DELETE er /v3/{project_id}/enterprise-router/instances/{id}` |
| `opentelekomcloud_er_route_table_v3` | terraform er route-tables | `DELETE er /v3/{project_id}/enterprise-router/{instance_id}/route-tables/{id}` |
| `opentelekomcloud_er_vpc_attachment_v3` | terraform er vpc-attachments | `DELETE er /v3/{project_id}/enterprise-router/{instance_id}/vpc-attachments/{id}` |
| `opentelekomcloud_er_association_v3` | terraform er associations | `POST er .../{instance_id}/route-tables/{route_table_id}/disassociate` with the attachment; gone when the associations of the table no longer name it |
| `opentelekomcloud_er_propagation_v3` | terraform er propagations | `POST er .../{instance_id}/route-tables/{route_table_id}/disable-propagations` with the attachment; gone when the propagations no longer name it |
| `opentelekomcloud_er_static_route_v3` | terraform er static-routes | `DELETE er /v3/{project_id}/enterprise-router/route-tables/{route_table_id}/static-routes/{id}` |
| `opentelekomcloud_identity_group_v3` | terraform iam groups | `DELETE iam /v3/groups/{id}` (domain level) |
| `opentelekomcloud_identity_role_assignment_v3` | terraform iam role-assignments | `DELETE iam /v3/domains/{domain_id}/groups/{group_id}/roles/{role_id}`, or `/v3/projects/{project_id}/...` for a project grant |
| `opentelekomcloud_identity_agency_v3` | terraform iam agencies | `DELETE iam /v3.0/OS-AGENCY/agencies/{id}` |
| `opentelekomcloud_identity_provider_v3` | terraform iam identity-providers | `DELETE iam /v3/OS-FEDERATION/identity_providers/{id}` (the id is its name, with the project code) |
| `opentelekomcloud_identity_mapping_v3` | terraform iam mappings | `DELETE iam /v3/OS-FEDERATION/mappings/{id}` (its mapping_id carries the project code) |
| `opentelekomcloud_identity_protocol_v3` | terraform iam protocols | `DELETE iam /v3/OS-FEDERATION/identity_providers/{provider_id}/protocols/{protocol}` (saml or oidc, no code of its own) |
| `opentelekomcloud_identity_role_v3` | terraform iam custom-roles | `DELETE iam /v3.0/OS-ROLE/roles/{id}` (its display_name carries the project code) |
| `opentelekomcloud_fgs_function_v2` | terraform functiongraph functions | `DELETE functiongraph /v2/{project_id}/fgs/functions/{urn}` without the version, so every version goes; read at `.../config` |
| `opentelekomcloud_fgs_trigger_v2` | terraform functiongraph triggers | `DELETE functiongraph /v2/{project_id}/fgs/triggers/{function_urn}/{type}/{id}` |
| `opentelekomcloud_kms_key_v1` | terraform kms keys | `POST kms /v1.0/{project_id}/kms/schedule-key-deletion`; the key pending deletion is kept by the owner's word |
| `opentelekomcloud_cts_tracker_v3` | terraform cts trackers | `DELETE cts /v3/{project_id}/trackers?tracker_name=system`: the owner allows the system tracker to be taken over and deleted; its name needs no project code |
| `opentelekomcloud_enterprise_project_v1` | terraform eps enterprise-projects | `POST eps /v1.0/enterprise-projects/{id}/action` disable (an enterprise project cannot be deleted); the disabled project is kept by the owner's word |
| `opentelekomcloud_enterprise_vpn_gateway_v5` | terraform vpn vpn-gateways | `DELETE vpn /v5/{project_id}/vpn-gateways/{id}` |
| `opentelekomcloud_enterprise_vpn_customer_gateway_v5` | terraform vpn customer-gateways | `DELETE vpn /v5/{project_id}/customer-gateways/{id}` |
| `opentelekomcloud_enterprise_vpn_connection_v5` | terraform vpn vpn-connections | `DELETE vpn /v5/{project_id}/vpn-connection/{id}` |
| `opentelekomcloud_identity_provider` | terraform iam identity-providers | `DELETE iam /v3/OS-FEDERATION/identity_providers/{id}` |
| `opentelekomcloud_rms_policy_assignment_v1` | terraform rms policy-assignments | `DELETE rms /v1/resource-manager/domains/{domain_id}/policy-assignments/{id}` (domain token) |
| `opentelekomcloud_cts_event_notification_v3` | terraform cts notifications | `DELETE cts /v3/{project_id}/notifications?notification_id={id}`; gone when the SMN notifications no longer name it |
| `opentelekomcloud_smn_subscription_v2` | terraform smn subscriptions | `DELETE smn /v2/{project_id}/notifications/subscriptions/{urn}`; gone when the subscriptions no longer name it |
| `opentelekomcloud_identity_login_policy_v3`, `_password_policy_v3`, `_protection_policy_v3`, `opentelekomcloud_identity_acl_v3` | terraform iam login-policy, password-policy, protect-policy, acl-policy | a domain setting: `PUT iam /v3.0/OS-SECURITYPOLICY/domains/{domain_id}/...` with the value read before the first apply, proven by a read that answers it |
| `opentelekomcloud_rms_resource_recorder_v1` | terraform rms tracker-config | a domain setting: the recorder read before the first apply is put back, one that was not there is deleted |
| `opentelekomcloud_er_flow_log_v3` | terraform er flow-logs | `DELETE er /v3/{project_id}/enterprise-router/{instance_id}/flow-logs/{id}` |
| `opentelekomcloud_vpc_secgroup_v3` | terraform vpc security-groups | `DELETE vpc /v3/{project_id}/vpc/security-groups/{id}` |
| `opentelekomcloud_vpc_secgroup_rule_v3` | terraform vpc security-group-rules | `DELETE vpc /v3/{project_id}/vpc/security-group-rules/{id}` |
| `opentelekomcloud_vpc_route_v2` | terraform vpc routes | its own delete: `DELETE vpc /v2.0/vpc/routes/{id}` |
| `opentelekomcloud_vpc_route_table_route_v1` | terraform vpc routetable-routes | no delete of its own: `PUT vpc /v1/{project_id}/routetables/{route_table_id}` takes its destination out; gone when the table no longer names it (or the table or its VPC is gone) |
| `opentelekomcloud_vpc_peering_connection_accepter_v2` | terraform vpc peerings | deleted with what it belongs to: `DELETE vpc /v2.0/vpc/peerings/{id}` of the peering connection (its id is the peering's; either side may delete it) |
| `opentelekomcloud_obs_bucket_policy` | terraform obs bucket-policy | its own delete: `DELETE obs /{bucket}?policy`; gone when `GET /{bucket}?policy` answers 404 |
| `opentelekomcloud_cce_cluster_v3` | terraform cce clusters | `DELETE cce /api/v3/projects/{project_id}/clusters/{id}` with the flags of a cluster made by a REST call (`delete_evs`, `delete_eni`, `delete_net`, `delete_obs`, `delete_sfs`, `delete_efs`), after its node pools; read without the flags |
| `opentelekomcloud_cce_node_pool_v3` | terraform cce nodepools | `DELETE cce /api/v3/projects/{project_id}/clusters/{cluster_id}/nodepools/{id}`, before its cluster |
| `opentelekomcloud_compute_keypair_v2` | terraform ecs os-keypairs | `DELETE ecs /v2.1/{project_id}/os-keypairs/{name}` (its id is its name) |

Rules of a plan with CCE (dev ask 2026-12-14-tcp-bqxi-12), so that no private key lands in the plan or the state and
the destroy leaves nothing behind:

- A key pair gives its `public_key` in the plan. Without one the platform makes the pair and the private key lands in
  the state. A pair of the same name and key that is there already (`shared`) is refused: the run did not make it.
- A cluster sets `ignore_certificate_users_data = true` (else the state holds the private key of its admin), no
  `authenticating_proxy` and no `enable_deletion_protection`.
- A cluster sets `delete_all_storage = "true"` and `delete_all_network = "true"`. The destroy of Terraform runs before
  the end and takes the volumes and load balancers of the cluster only with them.
- A node pool carries `awb-project` and `awb-expiry` in `user_tags`, which go to the servers of its nodes.

A name carries the project code. A CTS key event notification takes no hyphen in its `notification_name`, so there
the code may stand with an underscore (`tcp_q7m4_alerts`); no other type takes that form.

With a CCE record of Terraform in the run the end deletes the Kubernetes objects first, then nodes and node pools,
then clusters, then the rest newest first and the elastic IP of a node last.

Kept by the owner's word of 2026-12-09 (`labtf.TF_KEPT`): an enterprise project, a WORM bucket and a KMS key pending
deletion may stay after the run. The end sends their action, reads them and sets them to kept with the reason, so
the end and the run evidence list them as kept by the owner's word and never as leftovers: a key whose read shows it
pending deletion, a project whose read shows it disabled, a WORM bucket (`worm_policy` in the state) whose delete did
not take; an imported bucket of a call is none of them, its end is the one above. A read that answers 404 counts as
removed. A `terraform destroy` leaves these records to the end.

The folder check compares every file `terraform init` unpacked from the mirror (the binary, README.md, LICENSE,
CHANGELOG.md) with the file of the same name in the mirror's zip; a file that is not in the zip is refused.
Besides the OpenTelekomCloud provider a folder may use the archive provider for its data source `archive_file` alone
(it zips files of the folder into the folder, for the code of a FunctionGraph function), with no provider block.

A domain setting (dev ask 2026-12-10-tcp-bqxi-13) is read by the key service with the domain token before the first
credential of a run whose folder names its type, and kept in the run record; a setting that cannot be read refuses
the credential. The folder's whole top folder (`terraform/` of `terraform/lab/hub`) and every local module a `.tf`
file names go to the Terraform unit, so a module added after the last `terraform init` and a file a module reads
with `file()` are there.

A folder that names a type outside this table gets no credential: `awb lab run terraform` prints every reason in
full, one per line (dev ask 2026-12-10-tcp-bqxi-25).

No state row is refused (dev ask 2026-12-10-tcp-bqxi-10). A type outside this table, a row without an id or with a
type or id out of form is recorded as kept, with the reason "unknown type, kept, listed for the owner" (or what
the row lacked), so the end and the evidence list it for the owner; a destroy that removes it from the state sets
it to removed. A composite id of the provider (`ROUTE_TABLE/ROUTE` of an ER static route) is split: the last part
is the id of the delete path, the first fills the parent the path names. A for_each key with a slash or a space
stays in the name. `awb lab run terraform record DIR` reports the state of a folder again with no plan and no
credential, so what an earlier report missed is recorded.

A resource that left the state after `awb lab run terraform destroy` is set to removed and read once: a read that
still answers leaves it unproven, `awb lab run status` lists it and the end deletes it. A read answered by a rate
limit (429) or a server error (5xx) proves nothing either way (ask 2026-12-15-tcp-bqxi-17): it is sent again after
1, 2 and 4 seconds, IAM reads go at most about three per second, and a read still limited (or not sent within 90
seconds) leaves the record unproven for now. The next report of the folder (`awb lab run terraform record DIR`, an
apply or a destroy) reads every unproven record of the folder again, and the end reads it before its deletes: still
limited there, it stays removed and unproven in the list instead of turning live.

An import of a group, an identity provider, an enterprise project, a VPC, a subnet, a security group or rule or an
OBS bucket the run made by a call does not add a second record (a security group of the v1 path imported as
`opentelekomcloud_vpc_secgroup_v3` included): the report after the apply turns the record of the call into the record of Terraform (same number, the
folder, the delete of its type), so the end deletes it once. `awb lab run terraform state-rm DIR ADDRESS` keeps the
record live and takes it out of the folder, so the destroy of the folder does not set it removed and the end deletes
it by its REST delete.

## Not a record of its own

| Call | Why |
| --- | --- |
| `POST .../cloudservers/{id}/attachvolume`, `.../action`, `.../os-getConsoleOutput` | an action on a resource that is there |
| `POST rds /v3/{project_id}/instances/{id}/action/startup`, `POST .../{id}/restart`, `POST cce .../clusters/{id}/operation/hibernate` | an action of the run: listed as an action, never a leftover |
| `POST vpc /v1/{project_id}/routetables/{id}/action` (associate) | undone by the end before the delete of a table of the run; on a table the run did not make the session disassociates itself |
| `PUT` or `PATCH` of a resource that is there (a rename, a PTR record of an elastic IP, a bucket policy) | a setting; it goes with its resource |
| `PUT` or `PATCH` of a path that ends in a platform id (`PUT vpc /v1/{project_id}/vpcs/{vpc_id}/subnets/{id}`, a rename), outside OBS and IAM (an IAM grant or membership, `PUT iam /v3/domains/{id}/groups/{id}/roles/{id}`, is made by such a PUT and is recorded) | the platform gives an id, a call never chooses one, so the call changes what is there even when the read before it answered 404 (VPC reads a subnet at `/v1/{project_id}/subnets/{id}`; tcp-qg4v ask 2026-12-05-1) |
| `POST ims /v2/cloudimages/{id}/upload`, `PUT ims /v2/images/{id}/file` | fills an image that is recorded already |
| OBS objects written by `awb lab obs put` | deleted with the bucket of the run (`awb/tcp/labobs.py`) |
