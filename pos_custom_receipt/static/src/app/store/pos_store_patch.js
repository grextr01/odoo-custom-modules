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
        if (this.config?.show_lbp_dual_currency) {
            return true;
        }
        return !!this.getCounterCurrency();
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
        
        let allCurrencies = [];
        try {
            allCurrencies = (this.models?.["res.currency"]?.getAll?.() || this.data?.models?.["res.currency"]?.getAll?.() || []);
        } catch (e) {
            allCurrencies = [];
        }
        const found = allCurrencies.find(c => c.id == counterId);
        if (found) {
            return found;
        }
        return {
            id: Number(counterId),
            name: "USD",
            symbol: "$",
            position: "before",
            decimal_places: 2,
        };
    },

    getExchangeRate() {
        if (this.config?.counter_currency_rate && this.config.counter_currency_rate > 0) {
            return this.config.counter_currency_rate;
        }
        return 89500.0;
    },

    getCounterRate() {
        const counter = this.getCounterCurrency();
        if (!counter) {
            return 1.0;
        }
        const rate = this.getExchangeRate();
        if (this.currency.name === 'LBP' && counter.name === 'USD') {
            return 1.0 / rate;
        } else if (this.currency.name === 'USD' && counter.name === 'LBP') {
            return rate;
        }
        return 1.0 / rate;
    },

    toCounterAmount(amountBase) {
        const counter = this.getCounterCurrency();
        if (!counter) return amountBase;
        const rate = this.getExchangeRate();
        if (this.currency.name === 'LBP' && counter.name === 'USD') {
            return amountBase / rate;
        } else if (this.currency.name === 'USD' && counter.name === 'LBP') {
            return amountBase * rate;
        }
        return amountBase / rate;
    },

    toBaseAmount(amountCounter) {
        const counter = this.getCounterCurrency();
        if (!counter) return amountCounter;
        const rate = this.getExchangeRate();
        if (this.currency.name === 'LBP' && counter.name === 'USD') {
            return amountCounter * rate;
        } else if (this.currency.name === 'USD' && counter.name === 'LBP') {
            return amountCounter / rate;
        }
        return amountCounter * rate;
    },

    formatCurrencyCustom(amount, currency) {
        if (!currency) return amount ? amount.toString() : "0";
        const decimals = currency.name === 'LBP' ? 0 : (currency.decimal_places !== undefined ? currency.decimal_places : 2);
        const formattedAmount = (amount || 0).toLocaleString('en-US', {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
        });
        const symbol = currency.symbol || (currency.name === 'LBP' ? 'ل.ل' : currency.name);
        return currency.position === 'after'
            ? `${formattedAmount} ${symbol}`
            : `${symbol} ${formattedAmount}`;
    },

    formatCounterAmount(amountBase) {
        const counter = this.getCounterCurrency();
        if (!counter) return "";
        const totalCounter = this.toCounterAmount(amountBase);
        return this.formatCurrencyCustom(totalCounter, counter);
    },

    isCounterCurrencyPaymentMethod(paymentMethod) {
        if (!paymentMethod) return false;
        if (paymentMethod.is_counter_currency) return true;
        const counter = this.getCounterCurrency();
        const counterId = counter?.id || this.company?.counter_currency_id?.id || this.company?.counter_currency_id;

        let journal = paymentMethod.journal_id;
        if (typeof journal === 'number' && this.models && this.models['account.journal']) {
            journal = this.models['account.journal'].get(journal);
        }
        const journalCurrId = journal?.currency_id?.id || journal?.currency_id;
        if (counterId && journalCurrId && journalCurrId === counterId) return true;

        const pmCurrId = paymentMethod.payment_currency_id?.id || paymentMethod.payment_currency_id || paymentMethod.currency_id?.id || paymentMethod.currency_id;
        if (counterId && pmCurrId && pmCurrId === counterId) return true;

        if (paymentMethod.name && (paymentMethod.name.includes('USD') || paymentMethod.name.includes('$'))) return true;
        if (journal?.name && (journal.name.includes('USD') || journal.name.includes('$'))) return true;

        return false;
    }
});
