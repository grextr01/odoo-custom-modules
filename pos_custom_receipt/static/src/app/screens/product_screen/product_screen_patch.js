import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { Input } from "@point_of_sale/app/generic_components/inputs/input/input";
import { patch } from "@web/core/utils/patch";
import { onMounted, onWillUnmount, reactive } from "@odoo/owl";

// Patch ProductScreen to listen to global "pos-search-enter" events and run the search/auto-select logic
patch(ProductScreen.prototype, {
    setup() {
        super.setup();
        
        const handleSearchEnter = async (ev) => {
            const barcode = ev.detail?.barcode;
            if (barcode) {
                this.pos.searchProductWord = barcode;
            }
            await this._doBarcodeSearch();
        };

        onMounted(() => {
            window.addEventListener("pos-search-enter", handleSearchEnter);
        });

        onWillUnmount(() => {
            window.removeEventListener("pos-search-enter", handleSearchEnter);
        });
    },

    _clearSearchInput() {
        this.pos.searchProductWord = "";
        this.numberBuffer.reset();
    },

    async _doBarcodeSearch() {
        this.pos._blockSearchInputOverride = true;
        const searchWord = this.pos.searchProductWord ? this.pos.searchProductWord.trim() : "";
        if (!searchWord) {
            this._clearSearchInput();
            setTimeout(() => {
                this.pos._blockSearchInputOverride = false;
            }, 800);
            return;
        }

        try {
            // 1. Try to find a product with exact barcode match locally first
            let product = this.pos.models["product.product"].getBy("barcode", searchWord);
            if (!product) {
                product = this.pos.models["product.product"].find(p => p.barcode === searchWord);
            }

            // Try product packaging barcode match
            if (!product) {
                const productPackaging = this.pos.models["product.packaging"].getBy("barcode", searchWord);
                product = productPackaging && productPackaging.product_id;
            }

            // Try standard barcode remote db lookup if not found locally
            if (!product) {
                try {
                    product = await this._getProductByBarcode({ base_code: searchWord });
                } catch (err) {
                    console.error("Error doing backend barcode search:", err);
                }
            }

            // If found an exact barcode match, add it to order and return without configuration popup
            if (product) {
                await reactive(this.pos).addLineToCurrentOrder({ product_id: product }, {}, false);
                return;
            }

            // 2. No direct barcode match, run standard DB search
            this.pos.searchProductWord = searchWord;
            await super.onPressEnterKey();

            // 3. Post-search: if exactly 1 product matches, auto-add it.
            const displayed = this.productsToDisplay;
            if (displayed && displayed.length === 1) {
                await this.addProductToOrder(displayed[0]);
            }
        } finally {
            this._clearSearchInput();
            setTimeout(() => {
                this.pos._blockSearchInputOverride = false;
            }, 800);
        }
    },

    async onPressEnterKey() {
        await this._doBarcodeSearch();
    }
});

// Patch the generic Input component to capture pressing the Enter key specifically on the product search bar
patch(Input.prototype, {
    setValue(newValue, tModel = this.props.tModel) {
        if (tModel && tModel[1] === "searchProductWord" && newValue) {
            if (tModel[0]._blockSearchInputOverride) {
                return;
            }
        }
        super.setValue(newValue, tModel);
    },

    onInputKeydown(event) {
        if (event.key === "Enter") {
            const tModel = this.props.tModel;
            if (tModel && tModel[1] === "searchProductWord") {
                event.preventDefault();
                event.stopPropagation();

                const [obj, key] = tModel;

                // Immediately block any setValue overrides
                obj._blockSearchInputOverride = true;

                // Read the raw value directly from the DOM input — not affected by debounce
                const rawValue = (event.target.value || "").trim();

                // CRITICAL: The paste's input event queued a debounced setValue("barcode")
                // which stored lastArgs = ["barcode"] inside the debounce closure.
                // Input.onPatched() calls this.setValue.cancel(true), which re-executes
                // setValue with whatever lastArgs contains.
                // We MUST overwrite lastArgs by calling the debounced setValue with ""
                // BEFORE canceling, so onPatched's cancel(true) harmlessly sets "" instead
                // of restoring the barcode.
                this.setValue("");           // overwrites lastArgs to [""]
                this.setValue.cancel(false); // cancels the timer, lastArgs stays [""]

                // Synchronously set the tModel value
                obj[key] = rawValue;

                // Clear the DOM input immediately for visual feedback
                event.target.value = "";

                // Dispatch custom event with the barcode value
                window.dispatchEvent(new CustomEvent("pos-search-enter", {
                    detail: { barcode: rawValue }
                }));
            }
        }
    }
});
