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
        if (!this.pos.showLbpDualCurrency) {
            return await super.addNewPaymentLine(paymentMethod);
        }

        const due_amount = this.currentOrder.get_due();
        const isCounter = this.pos.isCounterCurrencyPaymentMethod(paymentMethod);

        let amount_to_set = due_amount;
        let base_amount = due_amount;

        if (isCounter && due_amount > 0) {
            const rate = this.pos.getExchangeRate();
            if (this.pos.currency.name === 'LBP' || rate > 1.0) {
                amount_to_set = parseFloat((due_amount / rate).toFixed(2));
            } else {
                amount_to_set = parseFloat((due_amount * rate).toFixed(2));
            }
            base_amount = this.pos.toBaseAmount(amount_to_set);
        } else if (isCounter && due_amount <= 0) {
            amount_to_set = 0;
            base_amount = 0;
        }

        const result = await super.addNewPaymentLine(paymentMethod);
        const selectedLine = this.selectedPaymentLine;
        if (selectedLine) {
            selectedLine.update({ is_lbp: isCounter });
            if (isCounter) {
                selectedLine.amount_paid_native = amount_to_set;
                selectedLine.set_amount(base_amount);
            } else {
                selectedLine.amount_paid_native = due_amount;
                selectedLine.set_amount(due_amount);
            }
            selectedLine.update_currency_fields();
            this.numberBuffer.reset();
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
