# Permissions used by the TEM-TECH Communication backend.

# Product and inventory management
PRODUCT_VIEW = "product:view"
PRODUCT_CREATE = "product:create"
PRODUCT_UPDATE = "product:update"
PRODUCT_DELETE = "product:delete"
PRODUCT_PRICE_MANAGE = "product:price_manage"
INVENTORY_MANAGE = "inventory:manage"
INVENTORY_COST_VIEW = "inventory:cost_view"

# Order management
ORDER_VIEW_OWN = "order:view_own"
ORDER_VIEW_ALL = "order:view_all"
ORDER_UPDATE = "order:update"
ORDER_CANCEL = "order:cancel"
ORDER_CREATE = "order:create"

# Customer management
CUSTOMER_VIEW = "customer:view"
CUSTOMER_MANAGE = "customer:manage"

# Delivery management
DELIVERY_VIEW = "delivery:view"
DELIVERY_VIEW_ALL = "delivery:view_all"
DELIVERY_MANAGE = "delivery:manage"
DELIVERY_APPROVE = "delivery:approve"

# Engineer account management
ENGINEER_APPLY = "engineer:apply"
ENGINEER_REVIEW = "engineer:review"
ENGINEER_APPROVE = "engineer:approve"
ENGINEER_SUSPEND = "engineer:suspend"

# Staff access
STAFF_VIEW = "staff:view"
STAFF_MANAGE = "staff:manage"

# Privileged account and access governance
PRIVILEGED_ACCOUNT_MANAGE = "privileged_account:manage"
ROLE_MANAGE = "role:manage"
PERMISSION_MANAGE = "permission:manage"

# System configuration
SYSTEM_SETTINGS_VIEW = "system_settings:view"
SYSTEM_SETTINGS_MANAGE = "system_settings:manage"

# Reports and financial information
AUDIT_VIEW = "audit:view"
REPORTS_VIEW = "reports:view"
FINANCE_VIEW = "finance:view"

# Customer enquiry permissions
ENQUIRY_CREATE = "enquiry:create"
ENQUIRY_VIEW_OWN = "enquiry:view_own"
ENQUIRY_REPLY_OWN = "enquiry:reply_own"

# Staff enquiry permissions
ENQUIRY_VIEW = "enquiry:view"
ENQUIRY_REPLY = "enquiry:reply"

ALL_PERMISSIONS = (
    PRODUCT_VIEW, PRODUCT_CREATE, PRODUCT_UPDATE, PRODUCT_DELETE, PRODUCT_PRICE_MANAGE,
    INVENTORY_MANAGE, INVENTORY_COST_VIEW,
    ORDER_VIEW_OWN, ORDER_VIEW_ALL, ORDER_UPDATE, ORDER_CANCEL, ORDER_CREATE,
    CUSTOMER_VIEW, CUSTOMER_MANAGE,
    DELIVERY_VIEW, DELIVERY_VIEW_ALL, DELIVERY_MANAGE, DELIVERY_APPROVE,
    ENGINEER_APPLY, ENGINEER_REVIEW, ENGINEER_APPROVE, ENGINEER_SUSPEND,
    STAFF_VIEW, STAFF_MANAGE,
    PRIVILEGED_ACCOUNT_MANAGE, ROLE_MANAGE, PERMISSION_MANAGE,
    SYSTEM_SETTINGS_VIEW, SYSTEM_SETTINGS_MANAGE,
    AUDIT_VIEW, REPORTS_VIEW, FINANCE_VIEW,
    ENQUIRY_CREATE, ENQUIRY_VIEW_OWN, ENQUIRY_REPLY_OWN,
    ENQUIRY_VIEW, ENQUIRY_REPLY,
)

# Payments and transaction history
PAYMENT_VIEW_OWN = "payment:view_own"
PAYMENT_VIEW_ALL = "payment:view_all"
PAYMENT_MANAGE = "payment:manage"
TRANSACTION_VIEW_OWN = "transaction:view_own"

# Repairs, analytics and notifications
REPAIR_REQUEST = "repair:request"
REPAIR_VIEW_OWN = "repair:view_own"
REPAIR_VIEW = "repair:view"
REPAIR_MANAGE = "repair:manage"
ANALYTICS_VIEW = "analytics:view"
ANALYTICS_INGEST = "analytics:ingest"
NOTIFICATION_VIEW_OWN = "notification:view_own"
NOTIFICATION_MANAGE = "notification:manage"

ALL_PERMISSIONS = ALL_PERMISSIONS + (
    PAYMENT_VIEW_OWN, PAYMENT_VIEW_ALL, PAYMENT_MANAGE, TRANSACTION_VIEW_OWN,
    REPAIR_REQUEST, REPAIR_VIEW_OWN, REPAIR_VIEW, REPAIR_MANAGE,
    ANALYTICS_VIEW, ANALYTICS_INGEST,
    NOTIFICATION_VIEW_OWN, NOTIFICATION_MANAGE,
)
FINANCE_MANAGE = "finance:manage"
ALL_PERMISSIONS = ALL_PERMISSIONS + (FINANCE_MANAGE,)
CONTACT_VIEW = "contact:view"
CONTACT_MANAGE = "contact:manage"
ALL_PERMISSIONS = ALL_PERMISSIONS + (CONTACT_VIEW, CONTACT_MANAGE)
