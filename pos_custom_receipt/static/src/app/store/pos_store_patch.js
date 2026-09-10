import { PosStore } from "@point_of_sale/app/store/pos_store";
import { patch } from "@web/core/utils/patch";

patch(PosStore.prototype, {
    async setup() {
        await super.setup(...arguments);
        if (this.config) {
            this.config.pos = this;
        }
    },

    get showLbpDualCurrency() {
        if (!this.config?.show_lbp_dual_currency) {
            return false;
        }
        const counter = this.getCounterCurrency();
        return !!counter;
    },

    getCounterCurrency() {
        if (!this.config?.counter_currency_id) {
            return null;
        }
        const counterId = typeof this.config.counter_currency_id === 'object' 
            ? this.config.counter_currency_id.id 
            : this.config.counter_currency_id;
            
        if (!counterId) {
            return null;
        }
        
        const allCurrencies = this.models["res.currency"].getAll();
        return allCurrencies.find(c => c.id === counterId);
    },

    getCounterRate() {
        const counter = this.getCounterCurrency();
        if (!counter) {
            return 1.0;
        }
        const mainRate = this.currency.rate || 1.0;
        const counterRate = counter.rate || 1.0;
        return counterRate / mainRate;
    },

    formatCounterAmount(amountMain) {
        const counter = this.getCounterCurrency();
        if (!counter) {
            return "";
        }
        const exchangeRate = this.getCounterRate();
        const totalCounter = amountMain * exchangeRate;
        
        let formattedAmount;
        if (counter.name === 'LBP') {
            formattedAmount = Math.round(totalCounter).toLocaleString('en-US');
        } else {
            formattedAmount = totalCounter.toLocaleString('en-US', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            });
        }
        
        if (counter.position === 'after') {
            return `${formattedAmount} ${counter.symbol || (counter.name === 'LBP' ? 'L.L.' : counter.symbol)}`;
        } else {
            return `${counter.symbol || (counter.name === 'LBP' ? 'L.L.' : counter.symbol)} ${formattedAmount}`;
        }
    }
});
