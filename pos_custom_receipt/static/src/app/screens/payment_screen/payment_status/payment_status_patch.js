import { PaymentScreenStatus } from "@point_of_sale/app/screens/payment_screen/payment_status/payment_status";
import { usePos } from "@point_of_sale/app/store/pos_hook";
import { patch } from "@web/core/utils/patch";

patch(PaymentScreenStatus.prototype, {
    setup() {
        super.setup();
        this.pos = usePos();
    },

    get remainingLbpText() {
        const { order_has_zero_remaining, order_remaining, order_sign } = this.props.order.taxTotals;
        if (order_has_zero_remaining) {
            return this.pos.formatCounterAmount(0);
        }
        return this.pos.formatCounterAmount(order_sign * order_remaining);
    },

    get changeLbpText() {
        return this.pos.formatCounterAmount(this.props.order.get_change());
    }
});
