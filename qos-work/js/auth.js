// Authentication JavaScript for QoS Dashboard
class AuthManager {
    constructor() {
        this.token = localStorage.getItem('jwt_token');
        this.user = this.loadStoredUser();
        this.apiBase = ''; // Use relative path for production compatibility
        this.loginPage = '/login.html';
        this.dashboardPage = '/dashboard.html';
    }

    loadStoredUser() {
        try {
            return JSON.parse(localStorage.getItem('current_user') || 'null');
        } catch (error) {
            console.warn('Invalid current_user in localStorage, clearing session.', error);
            localStorage.removeItem('current_user');
            return null;
        }
    }

    currentPath() {
        return window.location.pathname || '/';
    }

    isLoginPage() {
        return this.currentPath().endsWith(this.loginPage);
    }

    navigate(path) {
        if (this.currentPath() !== path) {
            window.location.replace(path);
        }
    }

    clearSession() {
        this.token = null;
        this.user = null;
        localStorage.removeItem('jwt_token');
        localStorage.removeItem('current_user');
    }

    redirectToLogin() {
        this.navigate(this.loginPage);
    }

    redirectToDashboard() {
        this.navigate(this.dashboardPage);
    }

    // Login user
    async login(username, password) {
        try {
            const response = await fetch(`${this.apiBase}/api/auth/login`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ username, password })
            });

            if (!response.ok) {
                const error = await response.json();
                throw new Error(error.detail || 'Login failed');
            }

            const data = await response.json();
            
            // Store token and user info
            this.token = data.access_token;
            this.user = data.user;
            
            localStorage.setItem('jwt_token', this.token);
            localStorage.setItem('current_user', JSON.stringify(this.user));
            
            return data;
        } catch (error) {
            console.error('Login error:', error);
            throw error;
        }
    }

    // Logout user
    logout({ redirect = true } = {}) {
        this.clearSession();

        if (redirect) {
            this.redirectToLogin();
        }
    }

    // Check if user is authenticated
    async isAuthenticated() {
        // Check if we have valid token and user in memory
        if (this.token && this.user) {
            return true;
        }
        
        // If not in memory, check localStorage
        const storedToken = localStorage.getItem('jwt_token');
        const storedUser = localStorage.getItem('current_user');
        
        if (storedToken && storedUser) {
            try {
                this.token = storedToken;
                this.user = JSON.parse(storedUser);
                
                // Verify the token is still valid
                const isValid = await this.verifyToken();
                if (!isValid) {
                    this.clearSession();
                    return false;
                }
                
                return true;
            } catch (error) {
                console.warn('Invalid stored user data, clearing session.', error);
                this.clearSession();
                return false;
            }
        }
        
        return false;
    }

    // Get current user
    getCurrentUser() {
        return this.user;
    }

    // Get user permissions
    getUserPermissions() {
        if (!this.user) return {};
        
        // Get permissions based on role
        const rolePermissions = {
            'admin': {
                'view_metrics': true,
                'view_alerts': true,
                'view_anomalies': true,
                'view_predictions': true,
                'apply_optimizations': true,
                'resolve_alerts': true,
                'manage_users': true,
                'manage_system': true,
                'view_logs': true
            },
            'technician': {
                'view_metrics': true,
                'view_alerts': true,
                'view_anomalies': true,
                'view_predictions': true,
                'apply_optimizations': true,
                'resolve_alerts': true,
                'manage_users': false,
                'manage_system': false,
                'view_logs': true
            },
            'operator': {
                'view_metrics': true,
                'view_alerts': true,
                'view_anomalies': true,
                'view_predictions': true,
                'apply_optimizations': false,
                'resolve_alerts': false,
                'manage_users': false,
                'manage_system': false,
                'view_logs': false
            }
        };

        // Handle both role_name and role fields
        const roleName = (this.user.role_name || this.user.role || '').toLowerCase();
        return rolePermissions[roleName] || {};
    }

    // Check if user has specific permission
    hasPermission(permission) {
        const permissions = this.getUserPermissions();
        return permissions[permission] === true;
    }

    // Get authorization header
    getAuthHeader() {
        return this.token ? { 'Authorization': `Bearer ${this.token}` } : {};
    }

    // Make authenticated API request
    async apiRequest(endpoint, options = {}) {
        const defaultOptions = {
            headers: {
                'Content-Type': 'application/json',
                ...this.getAuthHeader()
            }
        };

        const finalOptions = {
            ...defaultOptions,
            ...options,
            headers: {
                ...defaultOptions.headers,
                ...options.headers
            }
        };

        try {
            const response = await fetch(`${this.apiBase}${endpoint}`, finalOptions);
            
            // Handle 401 Unauthorized
            if (response.status === 401) {
                this.logout();
                return;
            }

            // Handle other errors
            if (!response.ok) {
                const error = await response.json().catch(() => ({}));
                throw new Error(error.detail || `HTTP ${response.status}`);
            }

            return response;
        } catch (error) {
            console.error('API request error:', error);
            throw error;
        }
    }

    // Verify token
    async verifyToken() {
        if (!this.token) return false;

        try {
            const response = await fetch(`${this.apiBase}/api/auth/verify-token`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ token: this.token })
            });
            const data = await response.json();
            return data.valid;
        } catch (error) {
            console.error('Token verification error:', error);
            return false;
        }
    }

    // Initialize authentication - enhanced localStorage check
    async initialize() {
        // Refresh token and user from localStorage on page load
        this.token = localStorage.getItem('jwt_token');
        this.user = this.loadStoredUser();
        
        if (this.isLoginPage()) {
            if (!(await this.isAuthenticated())) {
                return false;
            }
            // Already logged in, redirect to dashboard
            this.redirectToDashboard();
            return false;
        }

        // Not on login page, check if authenticated
        if (!(await this.isAuthenticated())) {
            this.redirectToLogin();
            return false;
        }

        // Authenticated, stay on page
        return true;
    }
}

// Create global auth manager instance
const authManager = new AuthManager();

// UI Helper functions
function showLoginModal() {
    const modal = document.getElementById('loginModal');
    if (modal) {
        modal.style.display = 'flex';
    }
}

function hideLoginModal() {
    const modal = document.getElementById('loginModal');
    if (modal) {
        modal.style.display = 'none';
    }
}

async function handleLogin(event) {
    event.preventDefault();
    
    const username = document.getElementById('username').value;
    const password = document.getElementById('password').value;
    const errorElement = document.getElementById('loginError');
    const errorMessage = document.getElementById('errorMessage');
    const loginButton = document.getElementById('loginButton');

    if (!username || !password) {
        if (errorMessage) errorMessage.textContent = 'Veuillez remplir tous les champs';
        errorElement.style.display = 'block';
        return;
    }

    // Show loading state
    loginButton.disabled = true;
    loginButton.innerHTML = '<i class="fas fa-spinner fa-spin mr-2"></i>Connexion...';
    errorElement.style.display = 'none';

    try {
        await authManager.login(username, password);
        hideLoginModal();
        authManager.redirectToDashboard();
    } catch (error) {
        if (errorMessage) errorMessage.textContent = error.message || 'Erreur de connexion';
        errorElement.style.display = 'block';
    } finally {
        loginButton.disabled = false;
        loginButton.innerHTML = '<i class="fas fa-sign-in-alt mr-2"></i>Se connecter';
    }
}

function handleLogout() {
    if (confirm('Êtes-vous sûr de vouloir vous déconnecter ?')) {
        authManager.logout();
    }
}

// Update UI based on user role
function updateUIForUserRole() {
    const user = authManager.getCurrentUser();
    if (!user) return;

    const role = (user.role_name || user.role || '').toLowerCase();
    
    // Hide/show elements based on permissions
    const elements = {
        'admin-only': role === 'admin',
        'technician-only': role === 'technician' || role === 'admin',
        'operator-or-above': ['operator', 'technician', 'admin'].includes(role),
    };

    Object.entries(elements).forEach(([className, shouldShow]) => {
        document.querySelectorAll(`.${className}`).forEach(element => {
            element.style.display = shouldShow ? '' : 'none';
        });
    });

    // Update user info display
    const userInfoElement = document.getElementById('userInfo');
    if (userInfoElement) {
        userInfoElement.innerHTML = `
            <div class="flex items-center space-x-3">
                <div class="text-right">
                    <p class="font-semibold">${user.full_name || user.username}</p>
                    <p class="text-sm text-gray-400">${user.role_name || user.role || 'user'}</p>
                </div>
                <button onclick="handleLogout()" class="bg-red-600 hover:bg-red-700 px-3 py-2 rounded text-sm">
                    <i class="fas fa-sign-out-alt"></i>
                </button>
            </div>
        `;
    }
}

// Permission-based UI controls
function requirePermission(permission, element) {
    if (!authManager.hasPermission(permission)) {
        element.disabled = true;
        element.style.opacity = '0.5';
        element.title = 'Permission refusée';
        
        // Add click handler to show permission error
        element.addEventListener('click', (e) => {
            e.preventDefault();
            alert('Vous n\'avez pas la permission d\'effectuer cette action.');
        });
    }
}

// Apply permission checks to elements
function applyPermissionChecks() {
    // Apply optimizations permission
    document.querySelectorAll('[data-permission="apply_optimizations"]').forEach(element => {
        requirePermission('apply_optimizations', element);
    });

    // Apply resolve alerts permission
    document.querySelectorAll('[data-permission="resolve_alerts"]').forEach(element => {
        requirePermission('resolve_alerts', element);
    });

    // Apply manage users permission
    document.querySelectorAll('[data-permission="manage_users"]').forEach(element => {
        requirePermission('manage_users', element);
    });

    document.querySelectorAll('[data-permission="manage_system"]').forEach(element => {
        requirePermission('manage_system', element);
    });

    document.querySelectorAll('[data-permission="view_logs"]').forEach(element => {
        requirePermission('view_logs', element);
    });
}

// Initialize on page load
document.addEventListener('DOMContentLoaded', async () => {
    // Check authentication
    const isAuth = await authManager.initialize();
    if (!isAuth) return;

    // Update UI for user role
    updateUIForUserRole();
    
    // Apply permission checks
    applyPermissionChecks();
});

// Export for global use
window.authManager = authManager;
window.handleLogin = handleLogin;
window.handleLogout = handleLogout;
window.showLoginModal = showLoginModal;
window.hideLoginModal = hideLoginModal;
window.applyPermissionChecks = applyPermissionChecks;
