/** @odoo-module **/

import { Record } from "@web/model/relational_model/record";
import { patch } from "@web/core/utils/patch";

patch(Record.prototype, {
    async update(changes, options) {
        if (this.resModel === "quick.purchase.line" && "price_unit" in changes) {
            const oldValue = this.data.price_unit;
            const newValue = changes.price_unit;
            if (oldValue !== undefined && oldValue !== newValue) {
                if (confirm("Do you want to also update the product cost?")) {
                    changes.should_update_cost = true;
                } else {
                    changes.should_update_cost = false;
                }
            }
        }
        return super.update(changes, options);
    }
});
