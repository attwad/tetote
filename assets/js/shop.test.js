import { describe, it, expect, beforeEach, vi } from 'vitest';
import {
    getCart,
    saveCart,
    updateCartUI,
    showToast,
    getNewURL,
    toggleMobileMenu,
    toggleDrawer,
    toggleFilter,
    toggleStock,
    toggleSort,
    initHeaderScroll,
} from './shop.js';

describe('Shop Logic Tests', () => {
    beforeEach(() => {
        // Clear DOM and LocalStorage
        document.body.innerHTML = `
            <div id="toast-container"></div>
            <div id="nav">
                <span id="cart-count"></span>
                <span id="cart-count-mobile"></span>
            </div>
            <div id="mobile-menu-overlay" class="hidden opacity-0"></div>
            <div id="mobile-menu-drawer" class="-translate-x-full"></div>
        `;
        localStorage.clear();
        vi.clearAllTimers();
        vi.useFakeTimers();
    });

    describe('URL / Filter Logic', () => {
        const baseUrl = 'http://localhost/';

        it('toggleDrawer should add expanded=true', () => {
            const result = getNewURL(baseUrl, 'drawer');
            expect(result).toContain('expanded=true');
        });

        it('toggleDrawer should remove expanded=true if present', () => {
            const result = getNewURL(baseUrl + '?expanded=true', 'drawer');
            expect(result).not.toContain('expanded=true');
        });

        it('toggleFilter should add multiple values', () => {
            let url = getNewURL(baseUrl, 'filter', 'brand', 'bizen');
            url = getNewURL(url, 'filter', 'brand', 'seto');
            const params = new URL(url).searchParams;
            expect(params.getAll('brand')).toEqual(['bizen', 'seto']);
        });

        it('getNewURL should preserve expanded=true when toggling filters', () => {
            const start = baseUrl + '?expanded=true';
            const result = getNewURL(start, 'filter', 'brand', 'bizen', true);
            expect(result).toContain('expanded=true');
            expect(result).toContain('brand=bizen');
        });

        it('getNewURL should remove expanded when passed false', () => {
            const start = baseUrl + '?expanded=true';
            const result = getNewURL(start, 'filter', 'brand', 'bizen', false);
            expect(result).not.toContain('expanded=true');
        });

        it('toggleFilter should remove existing value', () => {
            const start = baseUrl + '?brand=bizen&brand=seto';
            const result = getNewURL(start, 'filter', 'brand', 'bizen');
            const params = new URL(result).searchParams;
            expect(params.getAll('brand')).toEqual(['seto']);
        });

        it('toggleStock should toggle in_stock', () => {
            const result = getNewURL(baseUrl, 'stock', null, 'in_stock');
            expect(result).toContain('stock=in_stock');
            const back = getNewURL(result, 'stock', null, 'in_stock');
            expect(back).not.toContain('stock=in_stock');
        });

        it('toggleStock should handle soon status', () => {
            const result = getNewURL(baseUrl, 'stock', null, 'soon');
            expect(result).toContain('stock=soon');
            const back = getNewURL(result, 'stock', null, 'soon');
            expect(back).not.toContain('stock=soon');
        });

        it('toggleStock should preserve expanded=true', () => {
            const start = baseUrl + '?expanded=true';
            const result = getNewURL(start, 'stock', null, 'in_stock');
            expect(result).toContain('expanded=true');
            expect(result).toContain('stock=in_stock');
        });

        it('any filter change should reset pagination', () => {
            const start = baseUrl + '?page=2';
            const result = getNewURL(start, 'filter', 'brand', 'bizen');
            expect(result).not.toContain('page=2');
        });

        it('toggleSort should add sort parameter', () => {
            const result = getNewURL(baseUrl, 'sort', null, 'price_asc');
            expect(result).toContain('sort=price_asc');
        });

        it('toggleSort should preserve expanded=true', () => {
            const start = baseUrl + '?expanded=true';
            const result = getNewURL(start, 'sort', null, 'price_asc');
            expect(result).toContain('expanded=true');
            expect(result).toContain('sort=price_asc');
        });

        it('toggleSort should call preventDefault when passed an event', () => {
            const event = { preventDefault: vi.fn() };
            toggleSort(event, 'price_asc');
            expect(event.preventDefault).toHaveBeenCalledTimes(1);
        });

        it('toggleSort should also support direct string value and clearing sort', () => {
            const cleared = getNewURL(baseUrl + '?sort=price_asc', 'sort', null, '');
            expect(cleared).not.toContain('sort=');
            expect(() => toggleSort('price_desc')).not.toThrow();
        });

        it('toggleFilter and toggleStock should call preventDefault', () => {
            const e1 = { preventDefault: vi.fn() };
            toggleFilter(e1, 'brand', 'bizen');
            expect(e1.preventDefault).toHaveBeenCalledTimes(1);

            const e2 = { preventDefault: vi.fn() };
            toggleStock(e2, 'in_stock');
            expect(e2.preventDefault).toHaveBeenCalledTimes(1);
        });
    });

    describe('Filter Drawer Logic', () => {
        beforeEach(() => {
            document.body.innerHTML += `
                <div id="filter-overlay" class="hidden opacity-0"></div>
                <aside id="filter-drawer"></aside>
            `;
        });

        it('toggleDrawer opens and closes on mobile without page reload', () => {
            Object.defineProperty(window, 'innerWidth', { value: 390, configurable: true });
            const drawer = document.getElementById('filter-drawer');
            const overlay = document.getElementById('filter-overlay');

            toggleDrawer();
            expect(drawer.classList.contains('open')).toBe(true);
            expect(overlay.classList.contains('show')).toBe(true);
            expect(document.body.classList.contains('overflow-hidden')).toBe(true);
            vi.advanceTimersByTime(20);
            expect(overlay.classList.contains('opacity-0')).toBe(false);

            toggleDrawer();
            expect(drawer.classList.contains('open')).toBe(false);
            expect(overlay.classList.contains('opacity-0')).toBe(true);
            overlay.dispatchEvent(new Event('transitionend'));
            expect(overlay.classList.contains('hidden')).toBe(true);
            expect(overlay.classList.contains('show')).toBe(false);
            expect(document.body.classList.contains('overflow-hidden')).toBe(false);
        });

        it('toggleDrawer navigates on desktop', () => {
            Object.defineProperty(window, 'innerWidth', { value: 1280, configurable: true });
            expect(() => toggleDrawer()).not.toThrow();
        });
    });

    describe('Header Scroll Logic', () => {
        it('toggles scrolled and hidden-up classes based on scroll direction', () => {
            document.body.innerHTML += `<header class="site-header"></header>`;
            const header = document.querySelector('.site-header');
            let currentY = 0;
            Object.defineProperty(window, 'scrollY', {
                get: () => currentY,
                configurable: true,
            });

            initHeaderScroll();

            // Scroll down past hideThreshold (300)
            currentY = 350;
            window.dispatchEvent(new Event('scroll'));
            expect(header.classList.contains('scrolled')).toBe(true);
            expect(header.classList.contains('hidden-up')).toBe(true);

            // Scroll up past showThreshold (150)
            currentY = 180;
            window.dispatchEvent(new Event('scroll'));
            expect(header.classList.contains('hidden-up')).toBe(false);

            // Scroll back to top
            currentY = 0;
            window.dispatchEvent(new Event('scroll'));
            expect(header.classList.contains('scrolled')).toBe(false);
            expect(header.classList.contains('hidden-up')).toBe(false);
        });
    });

    describe('showToast', () => {
        it('should return early if toast container is missing', () => {
            document.getElementById('toast-container').remove();
            expect(showToast('No container')).toBeUndefined();
        });

        it('should remove toast when close button is clicked', () => {
            const toast = showToast('Closable', 'error', 0);
            expect(toast.classList.contains('error')).toBe(true);
            toast.querySelector('.toast-close').click();
            expect(document.querySelector('.toast')).toBeNull();
        });

        it('should add a toast element to the container', () => {
            showToast('Test Message', 'info');
            const toast = document.querySelector('.toast');
            expect(toast).not.toBeNull();
            expect(toast.textContent).toContain('Test Message');
            expect(toast.classList.contains('info')).toBe(true);
        });

        it('should remove the toast after the duration and animationend', () => {
            const toast = showToast('Fade Out', 'info', 100);
            expect(document.querySelector('.toast')).not.toBeNull();

            vi.advanceTimersByTime(200);
            expect(toast.classList.contains('animate-fade-out')).toBe(true);
            toast.dispatchEvent(new Event('animationend'));
            expect(document.querySelector('.toast')).toBeNull();
        });
    });

    describe('Cart Logic', () => {
        it('getCart should return empty array initially', () => {
            expect(getCart()).toEqual([]);
        });

        it('saveCart should persist to localStorage and update UI', () => {
            const cart = [{ price_id: 'p1', qty: 2 }];
            saveCart(cart);

            expect(localStorage.getItem('cart')).toBe(JSON.stringify(cart));
            expect(document.getElementById('cart-count').textContent).toBe(' (1)');
            expect(document.getElementById('cart-count-mobile').textContent).toBe(' (1)');
        });

        it('updateCartUI should show unique product count', () => {
            localStorage.setItem('cart', JSON.stringify([
                { price_id: 'p1', qty: 1 },
                { price_id: 'p2', qty: 10 }
            ]));

            updateCartUI();
            expect(document.getElementById('cart-count').textContent).toBe(' (2)');
            expect(document.getElementById('cart-count-mobile').textContent).toBe(' (2)');
        });

        it('updateCartUI should be empty for 0 items', () => {
            localStorage.setItem('cart', JSON.stringify([]));
            updateCartUI();
            expect(document.getElementById('cart-count').textContent).toBe('');
            expect(document.getElementById('cart-count-mobile').textContent).toBe('');
        });

        it('saveCart([]) should clear the cart and UI', () => {
            localStorage.setItem('cart', JSON.stringify([{ price_id: 'p1', qty: 1 }]));
            saveCart([]);
            expect(localStorage.getItem('cart')).toBe('[]');
            expect(document.getElementById('cart-count').textContent).toBe('');
            expect(document.getElementById('cart-count-mobile').textContent).toBe('');
        });

        it('getCart should safely handle corrupted JSON and invalid items', () => {
            localStorage.setItem('cart', '{not valid json');
            expect(getCart()).toEqual([]);

            localStorage.setItem('cart', JSON.stringify({ not: 'an array' }));
            expect(getCart()).toEqual([]);

            localStorage.setItem('cart', JSON.stringify([
                { price_id: 'valid', qty: 2 },
                { price_id: 'zero', qty: 0 },
                { price_id: 'neg', qty: -3 },
                { price_id: 'nan', qty: null },
                null,
            ]));
            expect(getCart()).toEqual([{ price_id: 'valid', qty: 2 }]);
        });

        it('saveCart should not throw if localStorage.setItem throws', () => {
            const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
                throw new Error('QuotaExceededError');
            });
            expect(() => saveCart([{ price_id: 'p1', qty: 1 }])).not.toThrow();
            spy.mockRestore();
        });
    });

    describe('Mobile Menu Logic', () => {
        it('toggleMobileMenu should open the menu if closed', () => {
            const drawer = document.getElementById('mobile-menu-drawer');
            const overlay = document.getElementById('mobile-menu-overlay');

            toggleMobileMenu();

            expect(drawer.classList.contains('-translate-x-full')).toBe(false);
            expect(overlay.classList.contains('hidden')).toBe(false);

            vi.advanceTimersByTime(20);
            expect(overlay.classList.contains('opacity-0')).toBe(false);
            expect(document.body.classList.contains('overflow-hidden')).toBe(true);
        });

        it('toggleMobileMenu should close the menu if open', () => {
            const drawer = document.getElementById('mobile-menu-drawer');
            const overlay = document.getElementById('mobile-menu-overlay');

            // Set up as open
            drawer.classList.remove('-translate-x-full');
            overlay.classList.remove('hidden', 'opacity-0');
            document.body.classList.add('overflow-hidden');

            toggleMobileMenu();

            expect(drawer.classList.contains('-translate-x-full')).toBe(true);
            expect(overlay.classList.contains('opacity-0')).toBe(true);
            expect(document.body.classList.contains('overflow-hidden')).toBe(false);
        });
    });
});
