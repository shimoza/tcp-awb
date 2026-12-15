"""Terraform in a lab run, key service side (dev ask 2026-12-09-tcp-bqxi-4; the client is awb/labterraform.py).

Two actions of the op `lab_run`, both only inside the open run of the project on a lab tenant (never a customer
tenant, never tcp-10498):

    credential   a new temporary AK/SK and security token of the run's tenant from IAM
                 (POST /v3.0/OS-CREDENTIAL/securitytokens with the domain token of the admin login and a policy
                 built from the resource and data source types of the folder, `rights`; ask
                 2026-12-10-tcp-bqxi-1), valid
                 CRED_SECONDS (one hour) at most; IAM cannot take it back, so the client kills Terraform when it
                 runs out and asks for a new one per command. The answer carries it whole, once, to the client that
                 hands it to the Terraform process. It is never held, never logged and never written; the call log
                 of the service gets one line CRED with the seconds. With it come the ids the run recorded from
                 Terraform (the client refuses a plan that changes or deletes anything else).
    terraform    the client reports the state after an apply or a destroy (step applied or destroyed, the folder
                 relative to the project, one row per managed resource: type, address, id and the attributes a
                 delete needs). Each resource of a type of TF_DELETES becomes a create of the run with the REST
                 delete of that type, so `awb lab run end` deletes what is left and proves it gone with a read (404)
                 like every other create. A type outside TF_DELETES is refused before an apply by the client; one
                 that reaches the service anyway is recorded "not recorded" and the end names it. After a destroy a
                 recorded resource that left the state is set to removed and read once (`_prove_now`); a read that
                 still answers leaves it unproven, the status lists it and the end deletes it. After an apply (or a
                 record) a recorded resource that left the state is read once and set to removed only when the
                 read answers 404; otherwise it stays live and recorded for the folder (ask
                 2026-12-15-tcp-bqxi-22); a state that holds a removed and unproven record again makes it live.
"""
from __future__ import annotations

import json
import re
import time

from awb.tcp import labadmin

CRED_SECONDS = 3600
"""The life of the Terraform credential: one hour, the cap of the ask."""
CRED_MIN = 900
"""IAM gives a security token of 15 minutes at least."""
TF_DIR_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}(?:/[A-Za-z0-9_.-]{1,64}){0,7}$")
TF_ADDRESS_RE = re.compile(r"^[A-Za-z0-9_.\[\]\"-]{1,300}$")
TF_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
TF_ROW_ID_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,256}$")
ROW_TEXT_RE = re.compile(r"[^\x20-\x7e]")
CIDR_RE = re.compile(r"^[0-9A-Fa-f.:]{2,39}/[0-9]{1,3}$")
"""The destination of a route (an attribute of the state that holds a slash: no path takes it, only a body)."""
UNKNOWN_TYPE = "unknown type, kept, listed for the owner: the end has no delete for %s"
ODD_ROW = "kept, listed for the owner: the state row has %s"
"""The id of a state row: a composite id of the provider (an IAM role assignment) holds a slash. Only a value of
TF_ID_RE is put into a path."""
MAX_RESOURCES = 500

TF_DELETES: dict[str, tuple[str, str, str, str]] = {
    # type: (label, service, method, path; {id} and {attr} from the state)
    "opentelekomcloud_vpc_v1": ("vpc vpcs", "vpc", "DELETE", "/v1/{project_id}/vpcs/{id}"),
    "opentelekomcloud_vpc_subnet_v1": ("vpc subnets", "vpc", "DELETE",
                                       "/v1/{project_id}/vpcs/{vpc_id}/subnets/{id}"),
    "opentelekomcloud_networking_secgroup_v2": ("vpc security-groups", "vpc", "DELETE",
                                                "/v1/{project_id}/security-groups/{id}"),
    "opentelekomcloud_networking_secgroup_rule_v2": ("vpc security-group-rules", "vpc", "DELETE",
                                                     "/v1/{project_id}/security-group-rules/{id}"),
    "opentelekomcloud_vpc_eip_v1": ("vpc publicips", "vpc", "DELETE", "/v1/{project_id}/publicips/{id}"),
    "opentelekomcloud_vpc_route_table_v1": ("vpc routetables", "vpc", "DELETE", "/v1/{project_id}/routetables/{id}"),
    "opentelekomcloud_vpc_peering_connection_v2": ("vpc peerings", "vpc", "DELETE", "/v2.0/vpc/peerings/{id}"),
    "opentelekomcloud_nat_gateway_v2": ("nat nat_gateways", "nat", "DELETE", "/v2/{project_id}/nat_gateways/{id}"),
    "opentelekomcloud_nat_snat_rule_v2": ("nat snat_rules", "nat", "DELETE", "/v2/{project_id}/snat_rules/{id}"),
    "opentelekomcloud_compute_instance_v2": ("ecs servers", "ecs", "DELETE", "/v2.1/{project_id}/servers/{id}"),
    "opentelekomcloud_ecs_instance_v1": ("ecs cloudservers", "ecs", "POST", "/v1/{project_id}/cloudservers/delete"),
    "opentelekomcloud_blockstorage_volume_v2": ("evs volumes", "evs", "DELETE", "/v2/{project_id}/volumes/{id}"),
    "opentelekomcloud_evs_volume_v3": ("evs volumes", "evs", "DELETE", "/v2/{project_id}/volumes/{id}"),
    "opentelekomcloud_lb_loadbalancer_v3": ("elb loadbalancers", "elb", "DELETE",
                                            "/v3/{project_id}/elb/loadbalancers/{id}"),
    "opentelekomcloud_lb_listener_v3": ("elb listeners", "elb", "DELETE", "/v3/{project_id}/elb/listeners/{id}"),
    "opentelekomcloud_lb_pool_v3": ("elb pools", "elb", "DELETE", "/v3/{project_id}/elb/pools/{id}"),
    # the backend of a listener (asks 2026-12-14-tcp-bqxi-3 and -7), paths as the provider calls them
    "opentelekomcloud_lb_member_v3": ("elb members", "elb", "DELETE",
                                      "/v3/{project_id}/elb/pools/{pool_id}/members/{id}"),
    "opentelekomcloud_lb_monitor_v3": ("elb healthmonitors", "elb", "DELETE",
                                       "/v3/{project_id}/elb/healthmonitors/{id}"),
    "opentelekomcloud_lb_policy_v3": ("elb l7policies", "elb", "DELETE", "/v3/{project_id}/elb/l7policies/{id}"),
    "opentelekomcloud_lb_rule_v3": ("elb l7rules", "elb", "DELETE",
                                    "/v3/{project_id}/elb/l7policies/{policy_id}/rules/{id}"),
    # an IP address group of ELB v3 (asks of tcp-bqxi, 2026-12-15): DELETE and GET
    # /v3/{project_id}/elb/ipgroups/{ipgroup_id} of the ELB API reference in the docs mirror (apis_v3/ip_address_group);
    # the read after the delete is that GET
    "opentelekomcloud_lb_ipgroup_v3": ("elb ipgroups", "elb", "DELETE", "/v3/{project_id}/elb/ipgroups/{id}"),
    "opentelekomcloud_obs_bucket": ("obs bucket", "obs", "DELETE", "/{id}"),
    "opentelekomcloud_obs_bucket_object": ("obs object", "obs", "DELETE", "/{bucket}/{id}"),
    "opentelekomcloud_dns_zone_v2": ("dns zones", "dns", "DELETE", "/v2/zones/{id}"),
    "opentelekomcloud_lts_group_v2": ("lts groups", "lts", "DELETE", "/v2/{project_id}/groups/{id}"),
    "opentelekomcloud_smn_topic_v2": ("smn topics", "smn", "DELETE", "/v2/{project_id}/notifications/topics/{id}"),
    # Enterprise Router (ask 2026-12-09-tcp-bqxi-5): an association and a propagation are undone by a POST on their
    # route table and proven gone when its list no longer names the attachment
    "opentelekomcloud_er_instance_v3": ("er instances", "er", "DELETE",
                                        "/v3/{project_id}/enterprise-router/instances/{id}"),
    "opentelekomcloud_er_route_table_v3": ("er route-tables", "er", "DELETE",
                                           "/v3/{project_id}/enterprise-router/{instance_id}/route-tables/{id}"),
    "opentelekomcloud_er_vpc_attachment_v3": ("er vpc-attachments", "er", "DELETE",
                                              "/v3/{project_id}/enterprise-router/{instance_id}/vpc-attachments/{id}"),
    "opentelekomcloud_er_association_v3": ("er associations", "er", "POST",
                                           "/v3/{project_id}/enterprise-router/{instance_id}/route-tables/"
                                           "{route_table_id}/disassociate"),
    "opentelekomcloud_er_propagation_v3": ("er propagations", "er", "POST",
                                           "/v3/{project_id}/enterprise-router/{instance_id}/route-tables/"
                                           "{route_table_id}/disable-propagations"),
    "opentelekomcloud_er_static_route_v3": ("er static-routes", "er", "DELETE",
                                            "/v3/{project_id}/enterprise-router/route-tables/{route_table_id}/"
                                            "static-routes/{id}"),
    # IAM at domain level: the key service signs iam with a domain token and fills {domain_id}
    "opentelekomcloud_identity_group_v3": ("iam groups", "iam", "DELETE", "/v3/groups/{id}"),
    "opentelekomcloud_identity_role_assignment_v3": ("iam role-assignments", "iam", "DELETE",
                                                     "/v3/domains/{domain_id}/groups/{group_id}/roles/{role_id}"),
    "opentelekomcloud_identity_agency_v3": ("iam agencies", "iam", "DELETE", "/v3.0/OS-AGENCY/agencies/{id}"),
    # federation and custom roles (ask 2026-12-10-tcp-bqxi-7): the identity provider's id is its name
    "opentelekomcloud_identity_provider_v3": ("iam identity-providers", "iam", "DELETE",
                                              "/v3/OS-FEDERATION/identity_providers/{id}"),
    "opentelekomcloud_identity_mapping_v3": ("iam mappings", "iam", "DELETE", "/v3/OS-FEDERATION/mappings/{id}"),
    "opentelekomcloud_identity_protocol_v3": ("iam protocols", "iam", "DELETE",
                                              "/v3/OS-FEDERATION/identity_providers/{provider_id}/protocols/"
                                              "{protocol}"),
    "opentelekomcloud_identity_role_v3": ("iam custom-roles", "iam", "DELETE", "/v3.0/OS-ROLE/roles/{id}"),
    # FunctionGraph (ask 2026-12-10-tcp-bqxi-7): the function by its URN without the version, so every version goes
    "opentelekomcloud_fgs_function_v2": ("functiongraph functions", "functiongraph", "DELETE",
                                         "/v2/{project_id}/fgs/functions/{id}"),
    "opentelekomcloud_fgs_trigger_v2": ("functiongraph triggers", "functiongraph", "DELETE",
                                        "/v2/{project_id}/fgs/triggers/{function_urn}/{type}/{id}"),
    # the end schedules the deletion of a key; pending, it is kept by the owner's word (TF_KEPT)
    "opentelekomcloud_kms_key_v1": ("kms keys", "kms", "POST", "/v1.0/{project_id}/kms/schedule-key-deletion"),
    # the system tracker of the tenant: the owner allows it to be taken over and deleted
    "opentelekomcloud_cts_tracker_v3": ("cts trackers", "cts", "DELETE", "/v3/{project_id}/trackers"),
    # an enterprise project cannot be deleted: the end disables it and keeps it (TF_KEPT)
    "opentelekomcloud_enterprise_project_v1": ("eps enterprise-projects", "eps", "POST",
                                               "/v1.0/enterprise-projects/{id}/action"),
    "opentelekomcloud_enterprise_vpn_gateway_v5": ("vpn vpn-gateways", "vpn", "DELETE",
                                                   "/v5/{project_id}/vpn-gateways/{id}"),
    "opentelekomcloud_enterprise_vpn_customer_gateway_v5": ("vpn customer-gateways", "vpn", "DELETE",
                                                            "/v5/{project_id}/customer-gateways/{id}"),
    "opentelekomcloud_enterprise_vpn_connection_v5": ("vpn vpn-connections", "vpn", "DELETE",
                                                      "/v5/{project_id}/vpn-connection/{id}"),
    # the landing zone modules compliance, identity-federation and catalogue (ask 2026-12-10-tcp-bqxi-13)
    "opentelekomcloud_identity_provider": ("iam identity-providers", "iam", "DELETE",
                                           "/v3/OS-FEDERATION/identity_providers/{id}"),
    "opentelekomcloud_rms_policy_assignment_v1": ("rms policy-assignments", "rms", "DELETE",
                                                  "/v1/resource-manager/domains/{domain_id}/policy-assignments/{id}"),
    "opentelekomcloud_cts_event_notification_v3": ("cts notifications", "cts", "DELETE",
                                                   "/v3/{project_id}/notifications"),
    "opentelekomcloud_smn_subscription_v2": ("smn subscriptions", "smn", "DELETE",
                                             "/v2/{project_id}/notifications/subscriptions/{id}"),
    # domain settings: the end puts back the value the key service read before the first apply (TF_SETTINGS)
    "opentelekomcloud_identity_login_policy_v3": ("iam login-policy", "iam", "PUT",
                                                  "/v3.0/OS-SECURITYPOLICY/domains/{domain_id}/login-policy"),
    "opentelekomcloud_identity_password_policy_v3": ("iam password-policy", "iam", "PUT",
                                                     "/v3.0/OS-SECURITYPOLICY/domains/{domain_id}/password-policy"),
    "opentelekomcloud_identity_protection_policy_v3": ("iam protect-policy", "iam", "PUT",
                                                       "/v3.0/OS-SECURITYPOLICY/domains/{domain_id}/protect-policy"),
    "opentelekomcloud_identity_acl_v3": ("iam acl-policy", "iam", "PUT",
                                         "/v3.0/OS-SECURITYPOLICY/domains/{domain_id}/{acl}-acl-policy"),
    "opentelekomcloud_rms_resource_recorder_v1": ("rms tracker-config", "rms", "PUT",
                                                  "/v1/resource-manager/domains/{domain_id}/tracker-config"),
    # the partner landing zone network modules (ask 2026-12-10-tcp-bqxi-25), paths of the public TCP API docs
    "opentelekomcloud_er_flow_log_v3": ("er flow-logs", "er", "DELETE",
                                        "/v3/{project_id}/enterprise-router/{instance_id}/flow-logs/{id}"),
    "opentelekomcloud_vpc_secgroup_v3": ("vpc security-groups", "vpc", "DELETE",
                                         "/v3/{project_id}/vpc/security-groups/{id}"),
    "opentelekomcloud_vpc_secgroup_rule_v3": ("vpc security-group-rules", "vpc", "DELETE",
                                              "/v3/{project_id}/vpc/security-group-rules/{id}"),
    "opentelekomcloud_vpc_route_v2": ("vpc routes", "vpc", "DELETE", "/v2.0/vpc/routes/{id}"),
    # a route of a route table has no delete of its own: the PUT of its table takes its destination out (gone when
    # the table no longer names it, or the table or its VPC is gone)
    "opentelekomcloud_vpc_route_table_route_v1": ("vpc routetable-routes", "vpc", "PUT",
                                                  "/v1/{project_id}/routetables/{route_table_id}"),
    # the accepter is the peering connection seen from the accepting side (its id is the peering's): the end
    # deletes the peering connection it belongs to, which either side may do
    "opentelekomcloud_vpc_peering_connection_accepter_v2": ("vpc peerings", "vpc", "DELETE",
                                                            "/v2.0/vpc/peerings/{id}"),
    # its own delete DELETE /{bucket}?policy, read with GET /{bucket}?policy (404 when gone)
    "opentelekomcloud_obs_bucket_policy": ("obs bucket-policy", "obs", "DELETE", "/{bucket}"),
    # CCE (ask 2026-12-14-tcp-bqxi-12): the cluster goes with the query of a cluster made by a REST call
    # (labadmin.CLUSTER_DELETE_QUERY), the end sends the node pools before it (labadmin._end_order)
    "opentelekomcloud_cce_cluster_v3": ("cce clusters", "cce", "DELETE", "/api/v3/projects/{project_id}/clusters/{id}"),
    "opentelekomcloud_cce_node_pool_v3": ("cce nodepools", "cce", "DELETE",
                                          "/api/v3/projects/{project_id}/clusters/{cluster_id}/nodepools/{id}"),
    # a key pair of ECS has its name as its id
    "opentelekomcloud_compute_keypair_v2": ("ecs os-keypairs", "ecs", "DELETE", "/v2.1/{project_id}/os-keypairs/{id}"),
}
"""The resource types of the OpenTelekomCloud provider a Terraform run of a lab run may make, with the REST delete
the end of the run sends for what Terraform left (docs/lab-creates.md, section Terraform). The client refuses a plan
that makes any other type: development adds it here with its delete first."""


SETTING_BASE = "/v3.0/OS-SECURITYPOLICY/domains/{domain_id}/"
TF_SETTINGS: dict[str, tuple[str, ...]] = {
    # type: the paths of the domain setting it changes (an ACL of either kind: both are read)
    "opentelekomcloud_identity_login_policy_v3": (SETTING_BASE + "login-policy",),
    "opentelekomcloud_identity_password_policy_v3": (SETTING_BASE + "password-policy",),
    "opentelekomcloud_identity_protection_policy_v3": (SETTING_BASE + "protect-policy",),
    "opentelekomcloud_identity_acl_v3": (SETTING_BASE + "console-acl-policy", SETTING_BASE + "api-acl-policy"),
    "opentelekomcloud_rms_resource_recorder_v1": ("/v1/resource-manager/domains/{domain_id}/tracker-config",),
}
"""Types that change a setting of the account rather than make a resource (ask 2026-12-10-tcp-bqxi-13). Before the
first credential of a run whose folder names one, the key service reads the setting with the domain token and keeps
the answer in the run record; the end puts that value back (a recorder that was not there is deleted) and proves it
with a read that answers the same value."""
SETTING_NAMES = {"login-policy": "login_policy", "password-policy": "password_policy",
                 "protect-policy": "protect_policy", "console-acl-policy": "console_acl_policy",
                 "api-acl-policy": "api_acl_policy"}

FGS_TRIGGER_TYPES = ("TIMER", "APIG", "SMN", "LTS", "OBS", "DMS", "DDS", "KAFKA", "CTS")
"""The trigger types of FunctionGraph a delete path may name."""

TF_DATA_SERVICES: dict[str, str] = {
    # data source: the service it reads
    "opentelekomcloud_images_image_v2": "ims",          # ask 2026-12-10-tcp-bqxi-9
}
"""The data sources of a plan that read a service no type of TF_DELETES writes. The hosts of the Terraform uid
(seal/egress/ALLOW.md, set tf) are exactly iam, the services of TF_DELETES and these: a test holds them equal."""


# --------------------------------------------------------------------------- the rights of the credential (ask
# 2026-12-10-tcp-bqxi-1): the policy of the security token holds only what the types of the folder need

IAM_GROUP_GRANTS = tuple("iam:permissions:%s%s" % (verb, where) for verb in ("grantRoleTo", "revokeRoleFrom",
                                                                             "checkRoleFor", "listRolesFor")
                         for where in ("Group", "GroupOnDomain", "GroupOnProject"))
IAM_AGENCY_GRANTS = tuple("iam:permissions:%s%s" % (verb, where) for verb in ("grantRoleTo", "revokeRoleFrom",
                                                                              "checkRoleFor", "listRolesFor")
                          for where in ("Agency", "AgencyOnDomain", "AgencyOnProject"))
ROLE_READ = ("iam:roles:listRoles", "iam:roles:getRole")
IAM_RIGHTS: dict[str, tuple[str, ...]] = {
    # the IAM actions of the action list of the docs mirror (identity-access-management api-ref,
    # permissions_policies_and_supported_actions); never users, keys, memberships or MFA
    "opentelekomcloud_identity_group_v3": ("iam:groups:createGroup", "iam:groups:getGroup", "iam:groups:updateGroup",
                                           "iam:groups:deleteGroup", "iam:groups:listGroups"),
    "opentelekomcloud_identity_role_assignment_v3": IAM_GROUP_GRANTS + ROLE_READ,
    "opentelekomcloud_identity_agency_v3": ("iam:agencies:createAgency", "iam:agencies:getAgency",
                                            "iam:agencies:updateAgency", "iam:agencies:deleteAgency",
                                            "iam:agencies:listAgencies") + IAM_AGENCY_GRANTS + ROLE_READ,
    "opentelekomcloud_identity_role_v3": ("iam:roles:createRole", "iam:roles:updateRole", "iam:roles:deleteRole")
                                         + ROLE_READ,
    "opentelekomcloud_identity_provider_v3": tuple("iam:identityProviders:%sIdentityProvider" % v
                                                   for v in ("create", "get", "update", "delete"))
                                             + ("iam:identityProviders:listIdentityProviders",),
    "opentelekomcloud_identity_mapping_v3": tuple("iam:identityProviders:%sMapping" % v
                                                  for v in ("create", "get", "update", "delete"))
                                            + ("iam:identityProviders:listMappings",),
    "opentelekomcloud_identity_protocol_v3": tuple("iam:identityProviders:%sProtocol" % v
                                                   for v in ("create", "get", "update", "delete"))
                                             + ("iam:identityProviders:listProtocols",),
    "opentelekomcloud_enterprise_project_v1": ("eps:enterpriseProjects:create", "eps:enterpriseProjects:get",
                                               "eps:enterpriseProjects:list", "eps:enterpriseProjects:update",
                                               "eps:enterpriseProjects:enable", "eps:enterpriseProjects:disable"),
    "opentelekomcloud_identity_login_policy_v3": ("iam:securitypolicies:getLoginPolicy",
                                                  "iam:securitypolicies:updateLoginPolicy"),
    "opentelekomcloud_identity_password_policy_v3": ("iam:securitypolicies:getPasswordPolicy",
                                                     "iam:securitypolicies:updatePasswordPolicy"),
    "opentelekomcloud_identity_protection_policy_v3": ("iam:securitypolicies:getProtectPolicy",
                                                       "iam:securitypolicies:updateProtectPolicy"),
    "opentelekomcloud_identity_acl_v3": ("iam:securitypolicies:getConsoleAclPolicy",
                                         "iam:securitypolicies:updateConsoleAclPolicy",
                                         "iam:securitypolicies:getApiAclPolicy",
                                         "iam:securitypolicies:updateApiAclPolicy"),
}
IAM_RIGHTS["opentelekomcloud_identity_provider"] = IAM_RIGHTS["opentelekomcloud_identity_provider_v3"]
"""Types whose rights are single actions; every other type of TF_DELETES gets the actions of its own service."""
DATA_IAM_RIGHTS: dict[str, tuple[str, ...]] = {
    "opentelekomcloud_identity_role_v3": ROLE_READ,
    "opentelekomcloud_identity_group_v3": ("iam:groups:getGroup", "iam:groups:listGroups"),
    "opentelekomcloud_identity_project_v3": ("iam:projects:listProjectsForUser",),
    "opentelekomcloud_identity_agency_v3": ("iam:agencies:getAgency", "iam:agencies:listAgencies"),
    "opentelekomcloud_enterprise_project_v1": ("eps:enterpriseProjects:get", "eps:enterpriseProjects:list"),
}
"""IAM and EPS data sources: their reads only."""
DATA_PREFIXES: tuple[tuple[str, str], ...] = (
    ("opentelekomcloud_images_", "ims"), ("opentelekomcloud_compute_", "ecs"), ("opentelekomcloud_ecs_", "ecs"),
    ("opentelekomcloud_blockstorage_", "evs"), ("opentelekomcloud_evs_", "evs"),
    ("opentelekomcloud_networking_", "vpc"), ("opentelekomcloud_vpc_", "vpc"), ("opentelekomcloud_lb_", "elb"),
    ("opentelekomcloud_nat_", "nat"), ("opentelekomcloud_dns_", "dns"), ("opentelekomcloud_er_", "er"),
    ("opentelekomcloud_kms_", "kms"), ("opentelekomcloud_cts_", "cts"), ("opentelekomcloud_obs_", "obs"),
    ("opentelekomcloud_enterprise_vpn_", "vpn"), ("opentelekomcloud_lts_", "lts"), ("opentelekomcloud_smn_", "smn"),
    ("opentelekomcloud_fgs_", "functiongraph"), ("opentelekomcloud_rms_", "rms"))
"""Any other data source of the provider reads one service of the Terraform uid's list: get and list there."""
LOCAL_DATA = ("archive_file",)
"""Data sources that reach no service (the archive provider zips files of the folder)."""
BASE_RIGHTS = ("iam:projects:listProjectsForUser",)
"""What every run needs: the provider finds the project of the region by its name."""
DENIED = ("iam:users:*", "iam:credentials:*", "iam:mfa:*", "iam:tokens:*",
          "iam:projects:createProject", "iam:projects:updateProject", "iam:projects:deleteProject",
          "iam:permissions:addUserToGroup", "iam:permissions:removeUserFromGroup",
          "iam:permissions:listRolesForUserOnProject")
"""A Deny before every Allow: the credential never makes a user or a key, never puts a user into a group and never
changes a project, whatever the login could do. The security policies of the account are no longer denied: a
setting type of the folder allows its own get and update (TF_SETTINGS), and the end puts the value back."""
MAX_TYPES = 200


BACKEND_S3_TYPE = "awb_backend_s3"
BACKEND_S3_RIGHTS = ("obs:bucket:HeadBucket", "obs:bucket:ListBucket", "obs:object:GetObject", "obs:object:PutObject",
                     "obs:object:DeleteObject")
"""The rights of a Terraform S3 backend on an OBS bucket of the lab tenant (state, lock file and its delete): the
client names the pseudo data type when the folder's backend block is "s3" (ask 2026-12-11-tcp-bqxi-6/-7)."""


def _data_rights(rtype: str) -> tuple[str, ...] | None:
    if rtype == BACKEND_S3_TYPE:
        return BACKEND_S3_RIGHTS
    if rtype in LOCAL_DATA:
        return ()
    if rtype in DATA_IAM_RIGHTS:
        return DATA_IAM_RIGHTS[rtype]
    if rtype.startswith("opentelekomcloud_identity_"):
        return None
    for prefix, service in DATA_PREFIXES:
        if rtype.startswith(prefix):
            return ("%s:*:get*" % service, "%s:*:list*" % service)
    return None


def rights(resources: list[str], data: list[str]) -> tuple[list[str], list[str]]:
    """(the Allow actions, the refusals) of a folder that uses these resource and data source types."""
    allow, out = list(BASE_RIGHTS), []
    for rtype in resources:
        if rtype not in TF_DELETES:
            out.append("resource type %s: the end of a run cannot delete it (ask development to add it)" % rtype)
        elif rtype in IAM_RIGHTS:
            allow += IAM_RIGHTS[rtype]
        else:
            allow.append("%s:*:*" % TF_DELETES[rtype][1])
    for rtype in data:
        got = _data_rights(rtype)
        if got is None:
            out.append("data source %s: no read right is known for it (ask development to add it)" % rtype)
        else:
            allow += got
    return sorted(set(allow)), out


def policy(allow: list[str]) -> dict:
    """auth.identity.policy of the security token: the Deny of DENIED, then the Allow of `allow`."""
    return build_policy(fit(list(allow), list(DENIED))[0], list(DENIED))


def _types(req: dict, key: str) -> list[str]:
    got = req.get(key)
    if not isinstance(got, list) or len(got) > MAX_TYPES or not all(
            isinstance(t, str) and re.match(r"^[a-z0-9_]{1,80}$", t) for t in got):
        raise _refused("refused: the credential takes the %s types of the folder (a list of at most %d names)"
                       % (key, MAX_TYPES))
    return sorted(set(got))


OWNER_WORD_KEPT = "the owner's word of 2026-12-09"
TF_KEPT: dict[str, tuple[str, str]] = {
    # type: (when the end keeps it, the reason the evidence names); "done": the end action took (the read shows the
    # key pending deletion, the project disabled); "failed": the delete did not take (a WORM bucket with locked
    # objects). A read that answers 404 still counts as removed.
    "opentelekomcloud_kms_key_v1": ("done", "pending deletion, kept by %s" % OWNER_WORD_KEPT),
    "opentelekomcloud_enterprise_project_v1": ("done", "disabled, kept by %s (an enterprise project cannot be "
                                                       "deleted)" % OWNER_WORD_KEPT),
    "worm bucket": ("failed", "a WORM bucket, kept by %s" % OWNER_WORD_KEPT),
}
"""What the end may leave behind by the owner's word of 2026-12-09 (ask 2026-12-09-tcp-bqxi-5): enterprise projects,
the WORM bucket and a KMS key pending deletion. The end sets them to kept with this reason, so the evidence names
them as kept by the owner's word and not as leftovers."""


def _refused(msg: str):
    return labadmin._refused(msg)


NO_TF_TENANT_LINE = ("refused: Terraform runs on the lab tenants only (tcp-10491, tcp-10497, tcp-10503), not on a "
                     "customer tenant")


def _open(svc, req: dict, uid: int, caller):
    """(project, alias, login, run, p) of an action of this module: the open run of the project on a lab tenant."""
    project = labadmin._project(svc, req, uid, caller)
    alias = req.get("tenant")
    if labadmin._is_customer(svc, alias):
        raise _refused(NO_TF_TENANT_LINE)
    _tenant, login = labadmin._tenant(svc, alias, project)
    p = svc.paths_fn()
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias)
    if run is None or req.get("run") != run["id"]:
        raise _refused(labadmin.NO_RUN_LINE % (project, alias, alias))
    return project, alias, login, run, p


TF_IMPORTS = ("opentelekomcloud_enterprise_project_v1", "opentelekomcloud_identity_group_v3",
              "opentelekomcloud_identity_provider", "opentelekomcloud_vpc_v1", "opentelekomcloud_vpc_subnet_v1",
              "opentelekomcloud_vpc_secgroup_v3", "opentelekomcloud_vpc_secgroup_rule_v3",
              "opentelekomcloud_networking_secgroup_v2", "opentelekomcloud_obs_bucket")
"""Types a plan may import, only by the id of a live create of the open run, made by a call or by Terraform (asks
of tcp-bqxi, 2026-12-15, and 2026-12-15-tcp-bqxi-13/-16 for the network and the bucket): the run owns it already, the
import changes who manages it, not whether the end deletes it. A bucket is imported by its name."""
_SECGROUP_FORMS = (("vpc", "DELETE", "/v1/{project_id}/security-groups/{id}"),
                   ("vpc", "DELETE", "/v3/{project_id}/vpc/security-groups/{id}"),
                   ("vpc", "DELETE", "/v2.0/security-groups/{id}"))
_RULE_FORMS = (("vpc", "DELETE", "/v1/{project_id}/security-group-rules/{id}"),
               ("vpc", "DELETE", "/v3/{project_id}/vpc/security-group-rules/{id}"),
               ("vpc", "DELETE", "/v2.0/security-group-rules/{id}"))
IMPORT_FORMS: dict[str, tuple] = {
    # a security group or a rule a call made by the v1, v3 or neutron form is the same group for both Terraform
    # types of it (labadmin.group_deleted reads all three forms the same way)
    "opentelekomcloud_vpc_secgroup_v3": _SECGROUP_FORMS,
    "opentelekomcloud_networking_secgroup_v2": _SECGROUP_FORMS,
    "opentelekomcloud_vpc_secgroup_rule_v3": _RULE_FORMS,
}
"""The recorded deletes of a call that stand for a resource of an import type, beside its own delete of TF_DELETES:
(service, method, path template), {id} the import id, any other {...} one path segment."""


def _template_re(template: str) -> re.Pattern:
    """The paths a delete template of TF_DELETES stands for: {id} captured, {project_id} and any other parent
    ({vpc_id} of a subnet) one segment each."""
    out = re.escape(template).replace(re.escape("{id}"), "(%s)" % TF_ID_RE.pattern.strip("^$"))
    return re.compile("^%s$" % re.sub(r"\\\{[a-z_]+\\\}", "[^/]+", out))


def _forms(rtype: str) -> tuple:
    _label, service, method, template = TF_DELETES[rtype]
    return ((service, method, template),) + tuple(f for f in IMPORT_FORMS.get(rtype, ())
                                                  if f != (service, method, template))


def import_id(rtype: str, delete: dict) -> str | None:
    """The import id of `rtype` a recorded delete stands for (the id in its path), None when it is no delete of
    that type."""
    if rtype not in TF_IMPORTS or not isinstance(delete, dict):
        return None
    for service, method, template in _forms(rtype):
        m = _template_re(template).match(str(delete.get("path") or ""))
        if m and (delete.get("method"), delete.get("service")) == (method, service):
            return m.group(1)
    return None


def _same_delete(a: dict, b: dict) -> bool:
    """True when two recorded deletes remove the same thing: method, service and path, {project_id} standing for the
    id of the project a call filled in."""
    if (a.get("method"), a.get("service")) != (b.get("method"), b.get("service")):
        return False
    pa, pb = str(a.get("path") or ""), str(b.get("path") or "")
    if pa == pb:
        return True
    pat = lambda p: "^%s$" % re.escape(p).replace(re.escape("{project_id}"), "[^/]+")  # noqa: E731
    return bool(re.match(pat(pa), pb) or re.match(pat(pb), pa))


def importable(run: dict) -> dict[str, list[str]]:
    """{type: ids} a plan of the run may import: the live creates of the run of a type of TF_IMPORTS, those Terraform
    recorded by their type and id, those a call made by the delete the type has in TF_DELETES (or one of its
    IMPORT_FORMS; a bucket by its name)."""
    out: dict[str, set] = {}
    for c in run.get("created", []):
        if c.get("state") != "live":
            continue
        if c.get("tf_id"):
            if c.get("tf_type") in TF_IMPORTS:
                out.setdefault(c["tf_type"], set()).add(str(c["tf_id"]))
            continue
        d = c.get("delete") if isinstance(c.get("delete"), dict) else {}
        for rtype in TF_IMPORTS:
            rid = import_id(rtype, d)
            if rid:
                out.setdefault(rtype, set()).add(rid)
    return {t: sorted(ids) for t, ids in sorted(out.items())}


def recorded_ids(run: dict) -> list[str]:
    """The ids the run recorded from Terraform and that are not removed yet: what a plan may change or delete."""
    return sorted({str(c.get("tf_id")) for c in run.get("created", []) if c.get("tf_id")
                   and (c.get("state") in ("live", "failed", "unrecorded") or c.get("tf_kept"))
                   and c.get("state") != "removed"})


MAX_ACTIONS, MAX_STATEMENTS, MAX_POLICY = 100, 8, 2000
"""The limits IAM puts on a policy: 8 statements of 100 actions (IAM.1028, IAM.1033 of the IAM API reference) and,
for the inline policy of a security token, about 2048 characters of compact JSON, whatever the actions (live probe
of 2026-12-10 on tcp-10503, evidence of tcp-bvem: 2041 taken, 2082 refused with "Policy size exceed limit or format
error." and no error code; the 6144 of IAM.1021 holds for a custom policy only). 2000 leaves a margin."""


def _size(policy: dict) -> int:
    return len(json.dumps(policy, separators=(",", ":")))


def fit(allow: list[str], deny: list[str]) -> tuple[list[str], list[str]]:
    """(allow, the resource types it names as a whole) within MAX_POLICY: while the policy is too long, the resource
    type with the most single actions (iam:permissions has 24 for a landing zone) becomes svc:type:*. The Deny is
    never shortened, so whatever DENIED names stays out of a collapsed type. Nothing becomes a whole service."""
    allow, whole = list(dict.fromkeys(allow)), []
    while _size(_statements(allow, deny)) > MAX_POLICY:
        groups: dict[str, list[str]] = {}
        for a in allow:
            svc, res, act = a.split(":", 2)
            if res != "*" and act != "*":
                groups.setdefault("%s:%s" % (svc, res), []).append(a)
        big = max(groups.items(), key=lambda kv: (len(kv[1]), kv[0]), default=(None, []))
        if len(big[1]) < 2:
            break
        at = allow.index(big[1][0])
        allow = [a for a in allow if a not in big[1]]
        allow.insert(min(at, len(allow)), big[0] + ":*")
        whole.append(big[0] + ":*")
    return allow, whole


def _statements(allow: list[str], deny: list[str]) -> dict:
    statements = [{"Effect": "Deny", "Action": list(deny)}] if deny else []
    statements += [{"Effect": "Allow", "Action": list(allow[i:i + MAX_ACTIONS])}
                   for i in range(0, len(allow), MAX_ACTIONS)]
    return {"Version": "1.1", "Statement": statements}
UNREGISTERED_RE = re.compile(r"Action '([a-z][a-zA-Z0-9]*:[a-zA-Z0-9*]+:[a-zA-Z0-9*]+)' has not been registered")


def build_policy(allow: list[str], deny: list[str]) -> dict:
    """auth.identity.policy within IAM's limits: one Deny of `deny` (when any), then the Allow of `allow` in
    statements of at most MAX_ACTIONS actions each. Over the limits it refuses (fit() comes first)."""
    out = _statements(allow, deny)
    if len(out["Statement"]) > MAX_STATEMENTS or _size(out) > MAX_POLICY:
        raise _refused("refused: the rights of this folder's types do not fit into one IAM policy (%d actions, at "
                       "most %d statements of %d and %d characters); split the folder"
                       % (len(allow) + len(deny), MAX_STATEMENTS, MAX_ACTIONS, MAX_POLICY))
    return out


def _token(signer, seconds: int, allow: list[str]):
    """((ak, sk, token), the evidence of the policy IAM took). IAM checks every action against its register: an
    action it answers IAM.1036 for is taken out and the call tried again, and the evidence names it (ask
    2026-12-10-tcp-bqxi-14). A 400 without a named action drops the Deny statement once, also named in the
    evidence. The credential is never asked for without a policy: any other refusal ends with IAM's code.
    KB-TLN2 (live, 2026-10-26): an inline policy on a token credential narrows OBS only; outside OBS the credential
    holds the rights of the admin login whatever the policy says, and the plan check is what holds the line."""
    deny, dropped = list(DENIED), []
    allow, whole = fit(list(allow), deny)
    for _try in range(len(allow) + len(deny) + 2):
        try:
            got, _life = signer._security_token(seconds, policy=build_policy(allow, deny))
        except labadmin.TokenRefused as err:
            if err.status != 400:
                raise _refused("refused: %s" % err) from None
            named = UNREGISTERED_RE.search(str(err)) if err.code == "IAM.1036" else None
            if named and named.group(1) in deny + allow:
                action = named.group(1)
                (deny if action in deny else allow).remove(action)
                dropped.append(action)
                if allow:
                    continue
            elif deny:
                dropped.append("the Deny statement (%s)" % (err.code or "no IAM code"))
                deny = []
                continue
            raise _refused("refused: %s%s" % (err, "; left out before: " + ", ".join(dropped) if dropped else "")) \
                from None
        shape = "Deny %d and Allow %d actions, %d characters" % (len(deny), len(allow),
                                                                _size(build_policy(allow, deny)))
        if whole:
            shape += "; whole resource types to fit IAM's 2048: " + ", ".join(whole)
        return got, shape + ("; IAM refused and left out: " + ", ".join(dropped) if dropped else "")
    raise _refused("refused: IAM refused every shape of the policy (%s)" % ", ".join(dropped))


def credential(svc, req: dict, uid: int, caller) -> dict:
    """The action credential: a temporary AK/SK and security token of the run's tenant, valid at most CRED_SECONDS."""
    project, alias, login, run, _p = _open(svc, req, uid, caller)
    resources, data = _types(req, "resources"), _types(req, "data")
    allow, refused = rights(resources, data)
    if refused:
        # the field error keeps every reason; the answer carries them as a list too, so the client prints each in
        # full on its own line (ask 2026-12-10-tcp-bqxi-25: the one-line relay form cut them after 300 characters)
        err = _refused("refused: " + "; ".join(refused))
        err.reasons = list(refused)
        raise err
    region = labadmin._regions(svc, alias)[0]
    signer = labadmin.auth(svc, alias, login, region)
    _read_settings(svc, _p, project, alias, signer, resources)
    seconds = CRED_SECONDS
    (ak, sk, token), shape = _token(signer, max(CRED_MIN, seconds), allow)
    info = signer.token(region)[1]
    # the provider's IAM client is a domain client only when it knows the account: without OS_DOMAIN_ID it signs
    # IAM calls with X-Project-Id and IAM refuses every IAM action at project scope (live probe 2026-12-10 on
    # tcp-10503, ask 2026-12-10-tcp-bqxi-21: GET /v3/roles 200 without the header, 403 iam:roles:listRoles with it,
    # with or without a policy)
    domain_id = signer.token("domain")[1].get("domain_id")
    svc._log(uid, alias, "admin", "CRED", "lab-run terraform", region,
             "ok %d s, %d actions, policy %s" % (seconds, len(allow), shape), project)
    return {"ok": True, "run": run["id"], "tenant": alias, "project": project, "region": region,
            "seconds": seconds, "expires": time.time() + seconds,
            "access": ak, "secret": sk, "securitytoken": token,
            "auth_url": labadmin.iam_base(region, svc.endpoint) + "/v3",
            "project_name": region, "project_id": info.get("project_id"),
            "domain_id": domain_id if isinstance(domain_id, str) and re.fullmatch(r"[0-9a-f]{32}", domain_id)
            else None,
            "recorded": recorded_ids(run), "importable": importable(run), "types": sorted(TF_DELETES),
            "asked": resources + data,
            "rights": allow, "policy_shape": shape}


def _read_settings(svc, p, project: str, alias: str, signer, resources: list[str]) -> None:
    """The value of each domain setting the folder's types change, read once per run before its first apply and kept
    in the run record (run["settings"]): the end puts it back. A setting that cannot be read refuses the credential,
    since it could not be restored."""
    paths = [path for t in resources for path in TF_SETTINGS.get(t, ())]
    if not paths:
        return
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias)
        have = dict(run.get("settings") or {})
    todo = [path for path in dict.fromkeys(paths) if path not in have]
    for path in todo:
        service = "rms" if "/resource-manager/" in path else "iam"
        try:
            status, _h, raw, _e = labadmin._send(svc, signer, run["id"], "GET", service, path, {}, None, {},
                                                 "domain" if service == "rms" else None, None, None)
        except labadmin.LabAdminError as err:
            raise _refused("refused: the setting %s cannot be read before the apply (%s), so the end could not put "
                           "it back" % (path.rsplit("/", 1)[1], err)) from None
        if status == 404:
            have[path] = {"status": 404}
            continue
        data = labadmin._parse(service, status, raw)[0] if status == 200 else None
        if status != 200 or not isinstance(data, dict):
            raise _refused("refused: the setting %s cannot be read before the apply (HTTP %d), so the end could not "
                           "put it back" % (path.rsplit("/", 1)[1], status))
        have[path] = {"status": 200, "body": data}
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias)
        run["settings"] = dict(have, **(run.get("settings") or {}))     # the value of the first read stays
        labadmin.save(p, run)


def setting_entry(e: dict, row: dict, settings: dict, region: str) -> dict:
    """The record of a domain setting of the state: its end puts back the value read before the apply."""
    rtype = row["type"]
    paths = TF_SETTINGS[rtype]
    if rtype == "opentelekomcloud_identity_acl_v3":
        kind = (row.get("attrs") or {}).get("type")
        paths = tuple(x for x in paths if x.endswith("/%s-acl-policy" % kind))
    if len(paths) != 1 or paths[0] not in settings:
        out = dict(e, delete={"method": "POST", "service": "terraform", "path": "/" + rtype, "region": region})
        labadmin.mark_kept(out, "kept, listed for the owner: the setting was not read before the apply, so the end "
                                "cannot put it back")
        return dict(out, tf_kept=True)
    path, saved = paths[0], settings[paths[0]]
    service = "rms" if "/resource-manager/" in path else "iam"
    scope = {"scope": "domain"} if service == "rms" else {}
    if saved.get("status") == 404:
        delete = dict({"method": "DELETE", "service": service, "path": path, "region": region}, **scope)
    else:
        delete = dict({"method": "PUT", "service": service, "path": path, "body": saved["body"], "region": region,
                       "check": "restored", "read": {"path": path}}, **scope)
    return dict(e, label="terraform %s" % TF_DELETES[rtype][0], state="live", delete=delete, setting=True)


def _fill(template: str, row: dict) -> str | None:
    attrs = row.get("attrs") if isinstance(row.get("attrs"), dict) else {}
    out = template
    for key in re.findall(r"\{([a-z_]+)\}", template):
        if key == "project_id" or (key == "domain_id" and not row.get("attrs", {}).get("domain_id")):
            continue
        value = row.get("id") if key == "id" else attrs.get(key)
        if not isinstance(value, str) or not TF_ID_RE.match(value):
            return None
        out = out.replace("{%s}" % key, value)
    return out


def _kept(base: dict, region: str, reason: str) -> dict:
    e = dict(base, tf_kept=True,
             delete={"method": "POST", "service": "terraform", "path": "/" + base["tf_type"], "region": region})
    labadmin.mark_kept(e, reason)
    return e


def _split_id(row: dict, template: str) -> dict:
    """A composite id of the provider (PARENT/ID, as an ER static route below its route table): the last part is the
    id of the delete path, the first fills the one parent the path names when the state has no such attribute."""
    rid = row["id"]
    parts = rid.split("/")
    if len(parts) < 2 or not all(TF_ID_RE.match(x) for x in parts):
        return row
    attrs = dict(row.get("attrs") or {})
    parents = [k for k in re.findall(r"\{([a-z_]+)\}", template) if k not in ("id", "project_id", "domain_id")]
    missing = [k for k in parents if not attrs.get(k)]
    if len(parts) == 2 and len(missing) == 1:
        attrs[missing[0]] = parts[0]
    return dict(row, id=parts[-1], attrs=attrs)


def entry(row: dict, region: str, folder: str) -> dict:
    """The create record of one resource of the state: its REST delete; a type outside TF_DELETES or a row that is
    not in plain form is kept and listed for the owner (ask 2026-12-10-tcp-bqxi-10: nothing made is ever left out);
    a known type without the attributes its delete needs is "not recorded" and the end settles it."""
    rtype, rid = row["type"], row["id"]
    known = TF_DELETES.get(rtype)
    base = {"label": "terraform %s" % rtype, "name": row["address"][:128], "tf_id": rid, "tf_dir": folder,
            "tf_type": rtype}
    if row.get("odd"):
        return _kept(base, region, ODD_ROW % row["odd"])
    if not known:
        return _kept(base, region, UNKNOWN_TYPE % rtype)
    if "/" in rid and rtype != "opentelekomcloud_identity_role_assignment_v3":
        row = _split_id(row, known[3])
    path = _fill(known[3], row)
    if path is None:
        return dict(base, state="unrecorded", delete={"method": "POST", "service": "terraform",
                                                      "path": "/" + rtype, "region": region})
    label, service, method, _t = known
    delete = {"method": method, "service": service, "path": path, "region": region}
    attrs = row.get("attrs") if isinstance(row.get("attrs"), dict) else {}
    if rtype == "opentelekomcloud_ecs_instance_v1":
        delete["body"] = {"servers": [{"id": rid}], "delete_publicip": True, "delete_volume": True}
    elif rtype in ("opentelekomcloud_er_association_v3", "opentelekomcloud_er_propagation_v3"):
        att = attrs.get("attachment_id")
        if not isinstance(att, str) or not TF_ID_RE.match(att):
            return dict(base, state="unrecorded", delete={"method": "POST", "service": "terraform",
                                                          "path": "/" + rtype, "region": region})
        listing = "associations" if rtype.endswith("association_v3") else "propagations"
        delete.update(body={"attachment_id": att}, check="absent", absent=att, rid=att,
                      read={"path": path.rsplit("/", 1)[0] + "/" + listing})
    elif rtype == "opentelekomcloud_identity_role_assignment_v3" and attrs.get("project_id"):
        delete["path"] = _fill("/v3/projects/{scope}/groups/{group_id}/roles/{role_id}",
                               dict(row, attrs=dict(attrs, scope=attrs["project_id"])))
        if delete["path"] is None:
            return dict(base, state="unrecorded", delete={"method": "POST", "service": "terraform",
                                                          "path": "/" + rtype, "region": region})
    elif rtype == "opentelekomcloud_kms_key_v1":
        delete = dict(labadmin.kms_delete("{project_id}", rid), region=region)
    elif rtype == "opentelekomcloud_cts_tracker_v3":
        name = attrs.get("tracker_name") or rid
        delete.update(query={"tracker_name": name, "tracker_type": "system"}, check="absent", absent=name,
                      rid=name, read={"path": path, "query": {"tracker_name": name}})
    elif rtype == "opentelekomcloud_cts_event_notification_v3":
        # DELETE /v3/{project_id}/notifications?notification_id=ID; gone when the list of SMN notifications lacks it
        delete.update(query={"notification_id": rid}, check="absent", absent=rid, rid=rid,
                      read={"path": path + "/smn"})
    elif rtype == "opentelekomcloud_smn_subscription_v2":
        # no read of one subscription: gone when the list of the project no longer names its URN
        delete.update(check="absent", absent=rid, rid=rid,
                      read={"path": "/v2/{project_id}/notifications/subscriptions", "query": {"limit": "100"}})
    elif rtype == "opentelekomcloud_rms_policy_assignment_v1":
        delete["scope"] = "domain"
    elif rtype == "opentelekomcloud_fgs_function_v2":
        urn = rid[:-len(":latest")] if rid.endswith(":latest") else rid
        delete["path"] = _fill(known[3], dict(row, id=urn))
        if delete["path"] is None:
            return dict(base, state="unrecorded", delete={"method": "POST", "service": "terraform",
                                                          "path": "/" + rtype, "region": region})
        delete["read"] = {"path": delete["path"] + "/config"}   # FunctionGraph reads a function at .../config
    elif rtype == "opentelekomcloud_fgs_trigger_v2" and attrs.get("type") not in FGS_TRIGGER_TYPES:
        return dict(base, state="unrecorded", delete={"method": "POST", "service": "terraform",
                                                      "path": "/" + rtype, "region": region})
    elif rtype == "opentelekomcloud_vpc_route_table_route_v1":
        dest = attrs.get("destination")
        if not isinstance(dest, str) or not CIDR_RE.match(dest):
            return dict(base, state="unrecorded", delete={"method": "POST", "service": "terraform",
                                                          "path": "/" + rtype, "region": region})
        # the check "routes" of labadmin: gone when the table holds the destination no longer (or answers 404)
        delete.update(body={"routetable": {"routes": {"del": [{"destination": dest}]}}}, check="routes")
    elif rtype == "opentelekomcloud_cce_cluster_v3":
        delete.update(query=dict(labadmin.CLUSTER_DELETE_QUERY), read={"path": path})   # the read takes no flag
    elif rtype == "opentelekomcloud_obs_bucket_policy":
        delete.update(query={"policy": ""}, read={"path": path, "query": {"policy": ""}, "method": "GET"})
    elif rtype == "opentelekomcloud_enterprise_project_v1":
        delete.update(body={"action": "disable"}, scope="domain", check="eps", rid=rid,
                      read={"path": path.rsplit("/", 1)[0]})
    out = dict(base, label="terraform %s" % label, state="live", delete=delete)
    kept = TF_KEPT.get("worm bucket" if rtype == "opentelekomcloud_obs_bucket" and attrs.get("worm") == "true"
                       else rtype)
    if kept:
        out.update(kept_if=kept[0], kept_word=kept[1])
    return out


def _rows(req: dict) -> list[dict]:
    rows = req.get("resources")
    if not isinstance(rows, list) or len(rows) > MAX_RESOURCES:
        raise _refused("refused: resources is a list of at most %d rows of the state" % MAX_RESOURCES)
    out = []
    for i, r in enumerate(rows, 1):
        # a row is never refused (ask 2026-12-10-tcp-bqxi-10): one the service cannot read in plain form is kept
        # and listed for the owner under a printable form of what it had
        r = r if isinstance(r, dict) else {}
        rtype, rid, addr = r.get("type"), r.get("id"), r.get("address")
        odd = []
        if not isinstance(rtype, str) or not re.match(r"^[a-z0-9_]{1,80}$", rtype):
            odd.append("a type out of form")
            rtype = "unknown_type"
        if not isinstance(addr, str) or not addr:
            odd.append("no address")
            addr = "row %d" % i
        elif not TF_ADDRESS_RE.match(addr):
            addr = ROW_TEXT_RE.sub("?", addr)[:300]       # a for_each key holds a slash or a space: kept readable
        if not isinstance(rid, str) or not rid:
            odd.append("no id")
            rid = "address:" + addr
        elif not TF_ROW_ID_RE.match(rid):
            odd.append("an id out of form")
            rid = "id:" + ROW_TEXT_RE.sub("?", rid)[:250]
        attrs = r.get("attrs") if isinstance(r.get("attrs"), dict) else {}
        row = {"type": rtype, "id": rid, "address": addr,
               "attrs": {k: v for k, v in attrs.items() if isinstance(k, str) and re.match(r"^[a-z_]{1,40}$", k)
                         and isinstance(v, str) and (TF_ID_RE.match(v) or k == "destination" and CIDR_RE.match(v))}}
        if odd:
            row["odd"] = " and ".join(odd)
        out.append(row)
    return out


def _follow(run: dict, row: dict, folder: str) -> None:
    """A resource the run recorded from Terraform that is now in the state of `folder` (imported there or back after
    a state-rm): the record names that folder, so its destroy proves it gone."""
    for c in run.get("created", []):
        if (c.get("tf_type"), str(c.get("tf_id"))) == (row["type"], row["id"]) \
                and c.get("state") in ("live", "failed", "unrecorded") and c.get("tf_dir") != folder:
            c["tf_dir"] = folder
            c.pop("tf_released", None)


def _adopt(run: dict, e: dict) -> dict | None:
    """The live create of a call of the run that the new state row `e` is (same delete): it becomes the record of
    Terraform (type, id, folder, its delete) and keeps its number; None when there is none."""
    for c in run.get("created", []):
        if c.get("tf_id") or c.get("state") not in ("live", "failed"):
            continue
        d = c.get("delete") if isinstance(c.get("delete"), dict) else {}
        if not _same_delete(d, e["delete"]) and not (
                e.get("tf_type") in TF_IMPORTS and import_id(e["tf_type"], d) == str(e.get("tf_id"))):
            # a security group a call made by the v1 form is the one a v3 type imports (IMPORT_FORMS)
            continue
        c.update({k: v for k, v in e.items() if k not in ("n", "at")})
        c["state"] = "live"
        c["adopted"] = "a create of a call of this run, imported into %s" % e["tf_dir"]
        c["origin"] = "call"
        c.pop("error", None)
        if c.get("tf_type") == "opentelekomcloud_obs_bucket" and c.pop("kept_word", None):
            # a WORM bucket a call made (ask 2026-12-15-tcp-bqxi-23): the end empties it by version and deletes it
            # (labobs.worm_left), the rule of a Terraform WORM bucket that stays (TF_KEPT) is not its rule
            c.pop("kept_if", None)
            c["worm"] = True
        return c
    return None


STATE_RM_LINE = ("refused: state-rm takes only a resource this run recorded from Terraform and holds as a live "
                 "create (%s is not one): awb lab run status lists them")


def _state_rm(svc, req: dict, uid: int, project: str, alias: str, run: dict, p, folder: str) -> dict:
    """The step state-rm (asks of tcp-bqxi, 2026-12-15): before `terraform state rm ADDRESS` in `folder` the resource
    of ADDRESS must be a live create the run recorded from Terraform. Its record stays live and leaves the folder
    (tf_released), so the destroy of the folder does not set it removed and the end deletes it by its REST delete."""
    address, rtype, rid = req.get("address"), req.get("type"), req.get("id")
    if not isinstance(address, str) or not 0 < len(address) <= 300 or ROW_TEXT_RE.search(address) \
            or not isinstance(rtype, str) \
            or not isinstance(rid, str) or not TF_ROW_ID_RE.match(rid):
        raise _refused("refused: state-rm takes the address, type and id of one resource of the state")
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias) or run
        c = next((c for c in run.get("created", []) if (c.get("tf_type"), str(c.get("tf_id"))) == (rtype, rid)
                  and c.get("state") in ("live", "failed")), None)
        if c is None:
            raise _refused(STATE_RM_LINE % address)
        if c.get("tf_dir") == folder:
            c.pop("tf_dir", None)
            c["tf_released"] = folder
        run.setdefault("terraform", []).append({"step": "state-rm", "dir": folder, "at": labadmin._now(),
                                                "address": address})
        labadmin.save(p, run)
    region = labadmin._regions(svc, alias)[0]
    svc._log(uid, alias, "admin", "TF STATE-RM", "lab-run terraform", region, "#%s" % c.get("n"), project)
    return {"ok": True, "run": run["id"], "step": "state-rm",
            "kept": {"n": c.get("n"), "label": c.get("label"), "name": c.get("name"), "state": c.get("state")}}


def report(svc, req: dict, uid: int, caller) -> dict:
    """The action terraform: the state after an apply (record what is new) or a destroy (prove what left)."""
    project, alias, login, run, p = _open(svc, req, uid, caller)
    step, folder = req.get("step"), req.get("dir")
    if step not in ("applied", "destroyed", "state-rm"):
        raise _refused("refused: a terraform report is the step applied, destroyed or state-rm")
    if not isinstance(folder, str) or not TF_DIR_RE.match(folder) or ".." in folder.split("/"):
        raise _refused("refused: the folder of a terraform report is a path inside the project folder")
    if step == "state-rm":
        return _state_rm(svc, req, uid, project, alias, run, p, folder)
    rows = _rows(req)
    region = labadmin._regions(svc, alias)[0]
    added, gone = [], []
    doubt: list[tuple] = []
    left: list[tuple] = []
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias) or run
        # by type and id: the id of a key pair, a bucket or an identity provider is its name, so two of them may
        # share one (ask 2026-12-14-tcp-bqxi-12)
        now_ids = {(r["type"], r["id"]) for r in rows}
        have = {(c.get("tf_type"), str(c.get("tf_id"))) for c in run.get("created", []) if c.get("tf_id")
                and c.get("state") in ("live", "failed", "unrecorded", "kept")}
        n = len(run.get("created", []))
        for r in rows:
            if (r["type"], r["id"]) not in have and _revive(run, r, folder):
                # a record an earlier report set to removed without a 404 proof and the state holds again (a state
                # restored after a test apply, ask 2026-12-15-tcp-bqxi-22): the one record is live again, never a
                # second one
                have.add((r["type"], r["id"]))
                continue
            if (r["type"], r["id"]) in have:
                if step == "applied":
                    _follow(run, r, folder)
                continue
            e = entry(r, region, folder)
            took = _adopt(run, e) if e.get("state") == "live" else None
            if took is not None:
                # an import of what a call of the run made: the one record goes over to Terraform, so the end
                # deletes it once
                have.add((r["type"], r["id"]))
                added.append(took)
                continue
            n += 1
            if r["type"] in TF_SETTINGS and not r.get("odd"):
                e = setting_entry(e, r, run.get("settings") or {}, region)
            e = dict(e, n=n, at=labadmin._now())
            run.setdefault("created", []).append(e)
            have.add((r["type"], r["id"]))
            added.append(e)
        for c in run.get("created", []):
            in_state = (c.get("tf_type"), c.get("tf_id")) in now_ids
            if c.get("tf_dir") == folder and c.get("tf_id") and not in_state and c.get("tf_kept") \
                    and c.get("state") == "kept":
                # kept for the owner because the end has no delete for it: Terraform removed it, no read can prove it
                c.update(state="removed", removed_in="terraform destroy", reason=None,
                         note="left the state; no read is known for its type")
                gone.append(c)
                continue
            if c.get("tf_dir") == folder and c.get("tf_id") and not in_state \
                    and c.get("state") in ("live", "failed", "unrecorded") and not c.get("kept_word"):
                # a key or an enterprise project the owner's word keeps stays live: the end takes its action, reads
                # it and names it kept
                if step == "applied" and c["state"] != "unrecorded":
                    # an apply or a record does not delete by itself what left the state (a state object deleted
                    # or replaced, ask 2026-12-15-tcp-bqxi-22): only a read that answers 404 sets it removed below
                    left.append((c.get("n"), dict(c.get("delete") or {})))
                    continue
                was = c["state"]
                c["state"] = "removed"
                c["removed_in"] = "terraform destroy"
                if was != "unrecorded":
                    c["unproven"] = True
                    doubt.append((run["id"], c.get("n"), dict(c.get("delete") or {})))
                gone.append(c)
        # what an earlier report of the folder left unproven (a read met a rate limit, ask 2026-12-15-tcp-bqxi-17)
        # is read again: `awb lab run terraform record DIR` proves it now
        again = {n for _r, n, _d in doubt}
        doubt += [(run["id"], c.get("n"), dict(c.get("delete") or {})) for c in run.get("created", [])
                  if c.get("tf_dir") == folder and c.get("state") == "removed" and c.get("unproven")
                  and c.get("n") not in again]
        run.setdefault("terraform", []).append({"step": step, "dir": folder, "at": labadmin._now(),
                                                "resources": len(rows)})
        labadmin.save(p, run)
    labadmin._prove_now(svc, p, alias, login, run["id"], doubt)
    gone, there = _prove_left(svc, p, project, alias, login, run, folder, left, gone)
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias) or run
        unproven = [c for c in run.get("created", []) if c.get("tf_dir") == folder and c.get("unproven")]
    svc._log(uid, alias, "admin", "TF %s" % step.upper(), "lab-run terraform", region,
             "%d new, %d gone" % (len(added), len(gone)), project)
    return {"ok": True, "run": run["id"], "step": step,
            "recorded": [{"n": e["n"], "label": e["label"], "name": e["name"], "state": e["state"],
                          "reason": e.get("reason")} for e in added],
            "removed": [{"n": c.get("n"), "label": c["label"], "name": c.get("name")} for c in gone],
            "unproven": [{"n": c.get("n"), "label": c["label"], "name": c.get("name")} for c in unproven],
            "still_there": [{"n": c.get("n"), "label": c["label"], "name": c.get("name")} for c in there]}


def _revive(run: dict, row: dict, folder: str) -> bool:
    """The record of the run of the type and id of `row` that is removed and unproven (no read answered 404 for it):
    live again in `folder`, the same number, so the end deletes it once. False when there is none."""
    for c in run.get("created", []):
        if (c.get("tf_type"), str(c.get("tf_id"))) == (row["type"], row["id"]) and c.get("state") == "removed" \
                and c.get("unproven") and not c.get("cleared"):
            c.update(state="live", tf_dir=folder, revived="the state of %s holds it again" % folder)
            for k in ("unproven", "removed_in", "tf_released"):
                c.pop(k, None)
            return True
    return False


def _prove_left(svc, p, project: str, alias: str, login: dict, run: dict, folder: str, left: list[tuple],
                gone: list[dict]) -> tuple[list[dict], list[dict]]:
    """The records of `folder` an apply or a record found no longer in the state (ask 2026-12-15-tcp-bqxi-22): one
    read each, outside the lock; a 404 sets it removed, any other answer (200, a rate limit) leaves it live and
    recorded for the folder, so a restored state and its destroy pass and the end deletes it once. (gone, still
    there)."""
    if not left:
        return gone, []
    items = [(n, d) for n, d in left if d.get("service") and d.get("path")]
    got = labadmin._proof_reads(svc, alias, login, run["id"], items)
    there = []
    with svc.lab.lock:
        run = labadmin.open_run(p, project, alias) or run
        for c in run.get("created", []):
            if c.get("n") not in {n for n, _d in left} or c.get("tf_dir") != folder \
                    or c.get("state") not in ("live", "failed"):
                continue
            if got.get(c.get("n")):
                c["state"] = "removed"
                c["removed_in"] = "left the state of %s, a read answered 404" % folder
                gone.append(c)
            else:
                there.append(c)
        labadmin.save(p, run)
    return gone, there
