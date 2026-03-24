"""Authentication middleware for JWT token verification."""
from fastapi import Request, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from typing import Optional
import logging

from backend.auth.jwt_handler import verify_token

logger = logging.getLogger(__name__)

security = HTTPBearer(auto_error=False)


async def get_current_user(credentials: Optional[HTTPAuthorizationCredentials] = None) -> dict:
    """Verify JWT token and return current user.
    
    Args:
        credentials: HTTP Authorization credentials
        
    Returns:
        Dictionary with user information
        
    Raises:
        HTTPException: If token is invalid or missing
    """
    if credentials is None:
        # No Authorization header provided - return None or raise based on endpoint requirements
        return None
    
    try:
        token = credentials.credentials
        payload = verify_token(token)
        
        if not payload:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        return {
            "username": payload.get("sub"),
            "role": payload.get("role", "user"),
        }
    except Exception as e:
        logger.error(f"Error verifying token: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def require_role(required_role: str):
    """Dependency to require a specific role."""
    async def role_checker(request: Request):
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        token = auth_header.replace("Bearer ", "")
        payload = verify_token(token)
        
        if not payload:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            )
        
        user_role = payload.get("role", "")
        
        # Role hierarchy: admin > network_engineer > technician > operator
        role_hierarchy = {
            "admin": 4,
            "network_engineer": 3,
            "technician": 2,
            "operator": 1,
        }
        
        user_level = role_hierarchy.get(user_role, 0)
        required_level = role_hierarchy.get(required_role, 0)
        
        if user_level < required_level:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{required_role}' or higher required",
            )
        
        return payload
    
    return role_checker


class WebSocketAuthMiddleware:
    """Middleware for WebSocket authentication."""
    
    async def authenticate_websocket(self, websocket: Request) -> Optional[dict]:
        """Authenticate WebSocket connection.
        
        Args:
            websocket: WebSocket request
            
        Returns:
            User info if authenticated, None otherwise
        """
        try:
            # Try to get token from query params
            token = websocket.query_params.get("token")
            
            if not token:
                # Try from headers
                auth_header = websocket.headers.get("Authorization")
                if auth_header and auth_header.startswith("Bearer "):
                    token = auth_header.replace("Bearer ", "")
            
            if not token:
                return None
            
            payload = verify_token(token)
            return payload
            
        except Exception as e:
            logger.error(f"WebSocket auth error: {e}")
            return None


# WebSocket auth instance
ws_auth = WebSocketAuthMiddleware()


async def broadcast_to_clients(message: dict, connections: list):
    """Broadcast message to all connected WebSocket clients.
    
    Args:
        message: Message to broadcast
        connections: List of WebSocket connections
    """
    disconnected = []
    for connection in connections:
        try:
            await connection.send_json(message)
        except Exception:
            disconnected.append(connection)
    
    # Clean up disconnected clients
    for conn in disconnected:
        if conn in connections:
            connections.remove(conn)
