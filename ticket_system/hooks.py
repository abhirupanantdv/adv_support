app_name = "ticket_system"
app_title = "Ticket System"
app_publisher = "AnantDV"
app_description = "AnantDV full-stack IT service management and support ticket system"
app_email = "support@anantdv.com"
app_license = "MIT"

required_apps = ["frappe", "erpnext"]

# Opening the site host lands on /ticket. Nested ticket paths stay on this page.
home_page = "ticket"
get_website_user_home_page = "ticket_system.install.get_home_page"

website_redirects = [
    {"source": "/", "target": "/ticket", "redirect_http_status": 302},
]

website_route_rules = [
    {"from_route": "/ticket/<path:app_path>", "to_route": "ticket"},
]

add_to_apps_screen = [
    {
        "name": "ticket_system",
        "logo": "/assets/ticket_system/images/logo.png",
        "title": "Tickets",
        "route": "/ticket",
        "has_permission": "ticket_system.api.check_app_permission",
        "sequence_id": 10,
    },
    {
        "name": "it_service_management",
        "logo": "/assets/ticket_system/images/it-service-management.svg",
        "title": "IT Service Management",
        "route": "/app/it-service-management",
        "has_permission": "ticket_system.itsm_install.has_app_permission",
    },
]

app_include_css = [
    "/assets/ticket_system/css/itsm_workspace.css",
]

app_include_js = [
    "/assets/ticket_system/js/itsm_workspace.js",
]

after_install = "ticket_system.install.after_install"
after_migrate = "ticket_system.install.after_migrate"

from ticket_system.priority import install_priority_aliases

install_priority_aliases()

fixtures = [
    {
        "dt": "Role",
        "filters": [
            [
                "role_name",
                "in",
                [
                    "Service Manager",
                    "Service Dispatcher",
                    "Service Engineer",
                    "Service Technician",
                    "Service Billing User",
                    "Service Contract Manager",
                    "Rental Manager",
                    "Rental User",
                    "Rental Billing User",
                    "Service Auditor",
                    "IT Service Analyst",
                    "IT Service Executive",
                    "ITSM Service Desk User",
                    "ITSM Technician",
                    "ITSM Problem Manager",
                    "ITSM Change Manager",
                    "ITSM CAB Member",
                    "ITSM Knowledge Manager",
                    "ITSM Service Manager",
                    "ITSM Administrator",
                ],
            ]
        ],
    },
    {
        "dt": "Workspace",
        "filters": [
            [
                "name",
                "in",
                [
                    "IT Service Management",
                    "Service Operations",
                    "Rental Management",
                    "Service Command Center",
                    "Rental Command Center",
                    "IT Services Executive",
                ],
            ]
        ],
    },
    {"dt": "Number Card", "filters": [["module", "=", "IT Service Management"]]},
    {"dt": "Dashboard Chart", "filters": [["module", "=", "IT Service Management"]]},
    {
        "dt": "Custom Field",
        "filters": [["module", "in", ["Ticket System", "IT Service Management"]]],
    },
    {"dt": "Property Setter", "filters": [["module", "=", "Ticket System"]]},
    {
        "dt": "Workflow",
        "filters": [
            [
                "name",
                "in",
                [
                    "Rental Contract Approval",
                    "Rental Ad-Hoc Charge Approval",
                    "Service Billing Adjustment Approval",
                ],
            ]
        ],
    },
    {
        "dt": "Workflow State",
        "filters": [
            [
                "workflow_state_name",
                "in",
                [
                    "Draft",
                    "Pending Approval",
                    "Approved",
                    "Active",
                    "Suspended",
                    "Expiring",
                    "Expired",
                    "Termination Requested",
                    "Terminated",
                    "Completed",
                    "Cancelled",
                    "Rejected",
                    "Billed",
                ],
            ]
        ],
    },
    {
        "dt": "Workflow Action Master",
        "filters": [
            [
                "workflow_action_name",
                "in",
                [
                    "Request Approval",
                    "Approve",
                    "Activate",
                    "Suspend",
                    "Resume",
                    "Request Termination",
                    "Terminate",
                    "Complete",
                    "Reject",
                    "Cancel",
                ],
            ]
        ],
    },
    {
        "dt": "Notification",
        "filters": [
            [
                "name",
                "in",
                [
                    "Rental Contract Approved",
                    "Rental Contract Activated",
                    "Rental Termination Requested",
                    "Rental Deployment Scheduled",
                    "Rental Deployment Completed",
                    "Rental Billing Run Ready",
                    "Rental Billing Run Error",
                    "Service Ticket Email Acknowledgement",
                ],
            ]
        ],
    },
    {
        "dt": "Custom DocPerm",
        "filters": [
            ["parent", "in", ["Asset", "Subscription"]],
            ["role", "in", ["Rental Manager", "Rental User", "Rental Billing User"]],
        ],
    },
]

doctype_js = {
    "Customer Equipment": "public/js/customer_equipment.js",
    "Service Contract": "public/js/service_contract.js",
    "Service Ticket": "public/js/service_ticket.js",
    "Service Job": "public/js/service_job.js",
    "Remote Support Session": "public/js/remote_support_session.js",
    "Service Expense": "public/js/service_expense.js",
    "Service Part Request": "public/js/service_part_request.js",
    "Rental Contract": "public/js/rental_contract.js",
    "Rental Deployment": "public/js/rental_deployment.js",
    "Equipment Meter Reading": "public/js/equipment_meter_reading.js",
    "Rental Billing Run": "public/js/rental_billing_run.js",
    "Rental Equipment Replacement": "public/js/rental_equipment_replacement.js",
    "Rental Return": "public/js/rental_return.js",
    "Service Billing Batch": "public/js/service_billing_batch.js",
    "Contract Renewal Opportunity": "public/js/contract_renewal_opportunity.js",
}

has_permission = {
    "Service Ticket": "ticket_system.permissions.service_ticket_has_permission",
    "Service Job": "ticket_system.service_operations.services.permissions.has_service_job_permission",
}

permission_query_conditions = {
    "Service Ticket": "ticket_system.permissions.service_ticket_query",
    "Service Job": "ticket_system.service_operations.services.permissions.service_job_query",
}

doc_events = {
    "User": {
        "on_update": "ticket_system.portal_customer.ensure_customer_for_user",
    },
    "Service Ticket": {
        "before_insert": "ticket_system.inbound_email.preserve_support_mail_ticket",
        "validate": "ticket_system.service_ticket.validate",
    },
    (
        "Service Job",
        "Major Incident",
        "ITSM Problem",
        "Service Part Request",
        "ITSM Priority Matrix",
        "Service Request Type",
        "IT Service Settings",
        "Problem Incident",
    ): {
        "validate": "ticket_system.priority.normalize_doc_priority",
    },
    "Comment": {
        "after_insert": [
            "ticket_system.ticket_reply.email_customer_reply",
            "ticket_system.service_operations.services.sla.refresh_open_pause",
        ],
    },
    "Communication": {
        "after_insert": "ticket_system.inbound_email.create_ticket_from_support_mail",
    },
    "Email Queue": {
        "on_update": "ticket_system.service_operations.services.acknowledgement.on_email_queue_update",
    },
    "Delivery Note": {
        "on_submit": "ticket_system.equipment_management.doctype.customer_equipment.customer_equipment.create_from_delivery_note",
    },
    "Sales Invoice": {
        "on_submit": [
            "ticket_system.equipment_management.doctype.customer_equipment.customer_equipment.update_from_sales_invoice",
            "ticket_system.rental_management.services.billing.handle_invoice_submitted",
            "ticket_system.service_billing.services.batch.handle_invoice_submitted",
        ],
        "on_cancel": [
            "ticket_system.rental_management.services.billing.handle_invoice_cancelled",
            "ticket_system.service_billing.services.batch.handle_invoice_cancelled",
        ],
        "on_trash": [
            "ticket_system.rental_management.services.billing.handle_invoice_deleted",
            "ticket_system.service_billing.services.batch.handle_invoice_deleted",
        ],
    },
}

scheduler_events = {
    "cron": {
        "* * * * *": [
            "ticket_system.service_operations.services.acknowledgement.apply_pending_acknowledgements",
        ],
    },
    "hourly": [
        "ticket_system.service_operations.services.notifications.evaluate_active_ticket_slas",
        "ticket_system.itsm.services.scheduler.evaluate_open_incidents",
    ],
    "daily": [
        "ticket_system.service_contracts.doctype.service_contract.service_contract.update_contract_statuses",
        "ticket_system.service_contracts.doctype.service_contract.service_contract.send_contract_expiry_notifications",
        "ticket_system.rental_management.services.scheduler.run_daily_rental_checks",
        "ticket_system.service_contracts.services.renewal.create_renewal_opportunities",
    ],
    "monthly": [
        "ticket_system.rental_management.services.scheduler.prepare_monthly_billing_candidates",
    ],
}

override_doctype_class = {
    "Email Queue": "ticket_system.service_operations.services.acknowledgement.ServiceEmailQueue",
}

override_doctype_dashboards = {
    "Customer Equipment": "ticket_system.config.customer_equipment_dashboard.get_data",
    "Serial No": "ticket_system.config.serial_no_dashboard.get_data",
    "Asset": "ticket_system.config.asset_dashboard.get_data",
}
