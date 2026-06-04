# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Resource Booking - Bill Customer",
    "version": "18.0.1.0.0",
    "category": "Appointments",
    "summary": (
        "Adds a 'Bill Customer' button on resource bookings that instantly "
        "creates a sale order linked to the booking and opens it."
    ),
    "author": "Custom",
    "license": "LGPL-3",
    "depends": ["sale_resource_booking"],
    "data": [
        "views/resource_booking_views.xml",
    ],
    "installable": True,
    "auto_install": False,
}
