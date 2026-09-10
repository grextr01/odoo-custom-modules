import { PaymentScreenPaymentLines } from "@point_of_sale/app/screens/payment_screen/payment_lines/payment_lines";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

patch(PaymentScreenPaymentLines.prototype, {
    setup() {
        super.setup();
        this.numberBuffer = useService("number_buffer");
    },

    toggleCurrency(line) {
        if (!this.pos.showLbpDualCurrency) {
            return;
        }

        const counter = this.pos.getCounterCurrency();
        if (!counter) return;

        // Toggle state
        line.update({ is_lbp: !line.is_lbp });

        // Update the buffer and trigger re-evaluation
        if (line.get_amount() === 0) {
            this.numberBuffer.reset();
        } else if (line.is_lbp) {
            const counterAmount = counter.name === 'LBP' 
                ? Math.round(this.pos.toCounterAmount(line.get_amount()))
                : Number(this.pos.toCounterAmount(line.get_amount()).toFixed(2));
            line.amount_paid_native = counterAmount;
            this.numberBuffer.set(counterAmount.toString());
        } else {
            line.amount_paid_native = line.get_amount();
            this.numberBuffer.set(line.get_amount().toFixed(this.pos.currency.decimal_places));
        }

        line.update_currency_fields();
        this.props.updateSelectedPaymentline();
    }
});
