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

        const selectedLine = this.selectedPaymentLine;
        if (selectedLine && amount !== null && amount !== false) {
            if (selectedLine.is_lbp && this.pos.showLbpDualCurrency) {
                // Keypad input is in Counter currency (e.g. $5.00 USD)
                selectedLine.amount_paid_native = amount;
                const baseAmount = this.pos.toBaseAmount(amount);
                super.updateSelectedPaymentline(baseAmount);
                selectedLine.update_currency_fields();
                return;
            } else {
                // Keypad input is in Base currency (e.g. 450,000 LBP)
                selectedLine.amount_paid_native = amount;
                super.updateSelectedPaymentline(amount);
                selectedLine.update_currency_fields();
                return;
            }
        }

        super.updateSelectedPaymentline(amount);
    },

    async addNewPaymentLine(paymentMethod) {
        const result = await super.addNewPaymentLine(paymentMethod);
        const selectedLine = this.selectedPaymentLine;
        if (selectedLine && this.pos.showLbpDualCurrency) {
            const isCounter = !!paymentMethod.is_counter_currency;
            selectedLine.update({ is_lbp: isCounter });
            selectedLine.update_currency_fields();
        }
        return result;
    },

    async addNewPaymentLineCounterCurrency(paymentMethod) {
        return this.addNewPaymentLine(paymentMethod);
    },

    async addNewPaymentLineUSD(paymentMethod) {
        return this.addNewPaymentLine(paymentMethod);
    },

    async validateOrder(isForceValidate) {
        if (this.pos.config.payment_tolerance) {
            const due = this.currentOrder.get_due();
            if (Math.abs(due) > 0 && Math.abs(due) <= this.pos.config.payment_tolerance) {
                const selectedLine = this.selectedPaymentLine || (this.paymentLines.length > 0 ? this.paymentLines[this.paymentLines.length - 1] : undefined);
                if (selectedLine) {
                    selectedLine.set_amount(selectedLine.get_amount() + due);
                    selectedLine.update_currency_fields();
                }
            }
        }
        await super.validateOrder(isForceValidate);
    }
});
