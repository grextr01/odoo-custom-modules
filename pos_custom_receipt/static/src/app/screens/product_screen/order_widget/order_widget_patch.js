import { usePos } from "@point_of_sale/app/store/pos_hook";
import { OrderWidget } from "@point_of_sale/app/generic_components/order_widget/order_widget";
import { patch } from "@web/core/utils/patch";

patch(OrderWidget.prototype, {
    setup() {
        super.setup();
        this.pos = usePos();
    },
    
    get showLbpTotal() {
        if (!this.pos?.showLbpDualCurrency) {
            return false;
        }
        const currentOrder = this.pos.get_order();
        return !!currentOrder;
    },
    
    get lbpTotalFormatted() {
        const currentOrder = this.pos.get_order();
        if (!currentOrder) {
            return "";
        }
        return this.pos.formatCounterAmount(currentOrder.get_total_with_tax());
    }
});
