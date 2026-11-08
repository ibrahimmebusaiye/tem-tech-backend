# Permissions used by the TEM-TECH Communication backend.

# Product and inventory management
PRODUCT_VIEW = "product:view"
PRODUCT_CREATE = "product:create"
PRODUCT_UPDATE = "product:update"
PRODUCT_DELETE = "product:delete"
INVENTORY_MANAGE = "inventory:manage"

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

# Reports and financial information
REPORTS_VIEW = "reports:view"
FINANCE_VIEW = "finance:view"

# Customer enquiry permissions
ENQUIRY_CREATE = "enquiry:create"
ENQUIRY_VIEW_OWN = "enquiry:view_own"
ENQUIRY_REPLY_OWN = "enquiry:reply_own"

# Staff enquiry permissions
ENQUIRY_VIEW = "enquiry:view"
ENQUIRY_REPLY = "enquiry:reply"

# Complete list of defined permissions
ALL_PERMISSIONS = (
    PRODUCT_VIEW,
    PRODUCT_CREATE,
    PRODUCT_UPDATE,
    PRODUCT_DELETE,
    INVENTORY_MANAGE,
    ORDER_VIEW_OWN,
    ORDER_VIEW_ALL,
    ORDER_UPDATE,
    ORDER_CANCEL,
    ORDER_CREATE,
    CUSTOMER_VIEW,
    CUSTOMER_MANAGE,
    DELIVERY_VIEW,
    DELIVERY_MANAGE,
    DELIVERY_APPROVE,
    ENGINEER_APPLY,
    ENGINEER_REVIEW,
    ENGINEER_APPROVE,
    ENGINEER_SUSPEND,
    STAFF_VIEW,
    STAFF_MANAGE,
    PRIVILEGED_ACCOUNT_MANAGE,
    ROLE_MANAGE,
    PERMISSION_MANAGE,
    REPORTS_VIEW,
    FINANCE_VIEW,
    ENQUIRY_CREATE,
    ENQUIRY_VIEW_OWN,
    ENQUIRY_REPLY_OWN,
    ENQUIRY_VIEW,
    ENQUIRY_REPLY,
)