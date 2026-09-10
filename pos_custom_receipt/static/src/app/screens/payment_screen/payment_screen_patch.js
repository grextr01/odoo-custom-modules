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
    },

    async addNewPaymentLineCounterCurrency(paymentMethod) {
        const result = await this.addNewPaymentLine(paymentMethod);
        if (result) {
            const selectedLine = this.selectedPaymentLine;
            if (selectedLine) {
                selectedLine.update({ is_lbp: true });
                this.numberBuffer.reset();
                this.updateSelectedPaymentline();
            }
        }
    },

    async addNewPaymentLineUSD(paymentMethod) {
        return this.addNewPaymentLineCounterCurrency(paymentMethod);
    },

    async validateOrder(isForceValidate) {
        if (this.pos.config.payment_tolerance) {
            const due = this.currentOrder.get_due();
            if (Math.abs(due) > 0 && Math.abs(due) <= this.pos.config.payment_tolerance) {
                const selectedLine = this.selectedPaymentLine || (this.paymentLines.length > 0 ? this.paymentLines[this.paymentLines.length - 1] : undefined);
                if (selectedLine) {
                    selectedLine.set_amount(selectedLine.get_amount() + due);
                }
            }
        }
        await super.validateOrder(isForceValidate);
    }
});
