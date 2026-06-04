import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { patch } from "@web/core/utils/patch";

patch(PaymentScreen.prototype, {
    updateSelectedPaymentline(amount = false) {
        if (amount === false) {
            if (this.numberBuffer.get() === null) {
                amount = null;
            } else if (this.numberBuffer.get() === "") {
                amount = 0;
            } else {
                amount = this.numberBuffer.getFloat();
            }
        }

        // If the selected line is in the counter currency, convert the amount using the POS store exchange rate
        const selectedLine = this.selectedPaymentLine;
        if (selectedLine && selectedLine.is_lbp && amount !== null && amount !== false) {
            if (this.pos.showLbpDualCurrency) {
                const exchangeRate = this.pos.getCounterRate();
                amount = amount / exchangeRate;
            }
        }

        super.updateSelectedPaymentline(amount);
    }
});
