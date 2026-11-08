from app.core import permissions as P
from app.core import roles as R


ROLE_PERMISSIONS = {
    R.CUSTOMER: {
        P.PRODUCT_VIEW,
        P.ORDER_CREATE,
        P.ORDER_VIEW_OWN,
        P.ORDER_CANCEL,
        P.ENGINEER_APPLY,
        P.DELIVERY_VIEW,
        P.ENQUIRY_CREATE,
        P.ENQUIRY_VIEW_OWN,
        P.ENQUIRY_REPLY_OWN,
    },

    R.ENGINEER: {
        P.PRODUCT_VIEW,
        P.ORDER_CREATE,
        P.ORDER_VIEW_OWN,
        P.ORDER_CANCEL,
        P.ENGINEER_APPLY,
        P.DELIVERY_VIEW,
    },

    R.STAFF: {
        P.PRODUCT_VIEW,
        P.PRODUCT_CREATE,
        P.PRODUCT_UPDATE,
        P.ORDER_VIEW_ALL,
        P.ORDER_UPDATE,
        P.CUSTOMER_VIEW,
        P.ENQUIRY_VIEW,
        P.ENQUIRY_REPLY,
        P.ENGINEER_REVIEW,
        P.STAFF_VIEW,
        P.DELIVERY_VIEW,
    },

    R.MANAGER: {
        P.PRODUCT_VIEW,
        P.PRODUCT_CREATE,
        P.PRODUCT_UPDATE,
        P.INVENTORY_MANAGE,
        P.ORDER_VIEW_ALL,
        P.ORDER_UPDATE,
        P.CUSTOMER_VIEW,
        P.CUSTOMER_MANAGE,
        P.ENGINEER_REVIEW,
        P.ENGINEER_APPROVE,
        P.REPORTS_VIEW,
        P.FINANCE_VIEW,
        P.ENQUIRY_VIEW,
        P.ENQUIRY_REPLY,
        P.STAFF_VIEW,
        P.DELIVERY_VIEW,
        P.DELIVERY_MANAGE,
        P.DELIVERY_APPROVE,
    },

    # ADMIN has full business access, but cannot govern privileged accounts.
    R.ADMIN: (
        set(P.ALL_PERMISSIONS)
        - {
            P.PRIVILEGED_ACCOUNT_MANAGE,
            P.ROLE_MANAGE,
            P.PERMISSION_MANAGE,
        }
    ),

    # SUPER_ADMIN has full business and access-governance authority.
    R.SUPER_ADMIN: set(P.ALL_PERMISSIONS),
}