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
        const exchangeRate = this.pos.getCounterRate();

        // Toggle state using update
        line.update({ is_lbp: !line.is_lbp });

        // Update the buffer and trigger re-evaluation
        if (line.get_amount() === 0) {
            this.numberBuffer.reset();
        } else if (line.is_lbp) {
            const counterAmount = counter.name === 'LBP' 
                ? Math.round(line.get_amount() * exchangeRate)
                : Number((line.get_amount() * exchangeRate).toFixed(2));
            this.numberBuffer.set(counterAmount.toString());
        } else {
            const mainAmount = line.get_amount();
            this.numberBuffer.set(mainAmount.toFixed(this.pos.currency.decimal_places));
        }

        // Trigger screen/order update
        this.props.updateSelectedPaymentline();
    }
});
