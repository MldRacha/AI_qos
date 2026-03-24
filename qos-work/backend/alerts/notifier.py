"""Notifier - Notification system for alerts (email simulation and dashboard alerts)."""
import logging
import json
from typing import Dict, List, Any, Optional, Callable
from datetime import datetime
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class NotificationChannel(Enum):
    """Notification channels."""
    EMAIL = "email"
    DASHBOARD = "dashboard"
    WEBSOCKET = "websocket"
    WEBHOOK = "webhook"
    SMS = "sms"


class NotificationPriority(Enum):
    """Notification priority levels."""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


@dataclass
class Notification:
    """Notification data structure."""
    id: str
    alert_id: str
    channel: NotificationChannel
    priority: NotificationPriority
    title: str
    message: str
    recipient: str
    timestamp: datetime
    status: str = "pending"  # pending, sent, failed
    error_message: Optional[str] = None


class EmailSimulator:
    """Simulates email notifications for alerts."""
    
    def __init__(self, log_file: str = "logs/email_notifications.log"):
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
    
    def send(self, alert: Any, recipient: str = "admin@algerietelecom.dz") -> bool:
        """
        Simulate sending an email notification.
        
        In production, this would connect to an SMTP server.
        For now, it logs to a file and returns success.
        """
        email_content = self._format_email(alert, recipient)
        
        # Log the email
        self._log_email(email_content)
        
        logger.info(f"[EMAIL SIMULATION] Alert '{alert.title}' sent to {recipient}")
        return True
    
    def _format_email(self, alert: Any, recipient: str) -> Dict[str, Any]:
        """Format alert as email content."""
        severity_emojis = {
            "critical": "🚨",
            "high": "🔴",
            "medium": "🟡",
            "low": "🟢",
            "info": "ℹ️"
        }
        
        emoji = severity_emojis.get(alert.severity.value, "📧")
        
        return {
            "to": recipient,
            "subject": f"{emoji} QoS Alert: {alert.title}",
            "body": f"""
Alert Notification
==================

Severity: {alert.severity.value.upper()}
Source: {alert.source.value}
Agent: {alert.agent_id}
Time: {alert.created_at.strftime('%Y-%m-%d %H:%M:%S UTC')}

Description:
{alert.description}

Recommended Actions:
{chr(10).join('- ' + action for action in alert.recommended_actions)}

---
This is an automated notification from the QoS Supervision System.
            """,
            "html_body": f"""
<div style="font-family: Arial, sans-serif; max-width: 600px;">
    <h2 style="color: #dc2626;">{emoji} QoS Alert: {alert.title}</h2>
    <table style="width: 100%; border-collapse: collapse;">
        <tr>
            <td style="padding: 8px; border: 1px solid #ddd; font-weight: bold;">Severity</td>
            <td style="padding: 8px; border: 1px solid #ddd;">{alert.severity.value.upper()}</td>
        </tr>
        <tr>
            <td style="padding: 8px; border: 1px solid #ddd; font-weight: bold;">Source</td>
            <td style="padding: 8px; border: 1px solid #ddd;">{alert.source.value}</td>
        </tr>
        <tr>
            <td style="padding: 8px; border: 1px solid #ddd; font-weight: bold;">Agent</td>
            <td style="padding: 8px; border: 1px solid #ddd;">{alert.agent_id}</td>
        </tr>
        <tr>
            <td style="padding: 8px; border: 1px solid #ddd; font-weight: bold;">Time</td>
            <td style="padding: 8px; border: 1px solid #ddd;">{alert.created_at.strftime('%Y-%m-%d %H:%M:%S UTC')}</td>
        </tr>
    </table>
    
    <h3 style="margin-top: 20px;">Description</h3>
    <p>{alert.description}</p>
    
    <h3>Recommended Actions</h3>
    <ul>
        {''.join(f'<li>{action}</li>' for action in alert.recommended_actions)}
    </ul>
    
    <hr style="margin-top: 30px;">
    <p style="font-size: 12px; color: #666;">
        This is an automated notification from the QoS Supervision System.
    </p>
</div>
            """
        }
    
    def _log_email(self, email_content: Dict[str, Any]) -> None:
        """Log email to file."""
        with open(self.log_file, 'a', encoding='utf-8') as f:
            f.write(f"\n{'='*60}\n")
            f.write(f"Timestamp: {datetime.utcnow().isoformat()}\n")
            f.write(f"To: {email_content['to']}\n")
            f.write(f"Subject: {email_content['subject']}\n")
            f.write(f"\nBody:\n{email_content['body']}\n")
            f.write(f"{'='*60}\n")
    
    def get_recent_emails(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent simulated emails from log."""
        if not self.log_file.exists():
            return []
        
        with open(self.log_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Parse emails from log
        emails = []
        sections = content.split('='*60)
        
        for section in sections[-limit*2:]:  # Get last N sections
            if 'To:' in section and 'Subject:' in section:
                lines = section.strip().split('\n')
                email_data = {}
                for line in lines:
                    if line.startswith('To:'):
                        email_data['to'] = line.replace('To:', '').strip()
                    elif line.startswith('Subject:'):
                        email_data['subject'] = line.replace('Subject:', '').strip()
                    elif line.startswith('Timestamp:'):
                        email_data['timestamp'] = line.replace('Timestamp:', '').strip()
                if email_data:
                    emails.append(email_data)
        
        return emails[-limit:]


class DashboardNotifier:
    """Manages dashboard alert notifications."""
    
    def __init__(self):
        self.active_notifications: Dict[str, Dict[str, Any]] = {}
        self.notification_history: List[Dict[str, Any]] = []
        self.subscribers: List[Callable] = []
    
    def send(self, alert: Any) -> bool:
        """Send notification to dashboard."""
        notification = {
            "id": f"DASH_{alert.id}",
            "alert_id": alert.id,
            "type": "alert",
            "severity": alert.severity.value,
            "title": alert.title,
            "message": alert.description,
            "agent_id": alert.agent_id,
            "source": alert.source.value,
            "timestamp": datetime.utcnow().isoformat(),
            "read": False,
            "actions": alert.recommended_actions
        }
        
        # Store notification
        self.active_notifications[notification["id"]] = notification
        self.notification_history.append(notification)
        
        # Notify subscribers
        self._notify_subscribers(notification)
        
        logger.info(f"[DASHBOARD] Alert '{alert.title}' sent to dashboard")
        return True
    
    def subscribe(self, callback: Callable) -> None:
        """Subscribe to dashboard notifications."""
        self.subscribers.append(callback)
        logger.info(f"New dashboard subscriber registered")
    
    def _notify_subscribers(self, notification: Dict[str, Any]) -> None:
        """Notify all subscribers of new notification."""
        for callback in self.subscribers:
            try:
                callback(notification)
            except Exception as e:
                logger.error(f"Dashboard subscriber error: {e}")
    
    def mark_as_read(self, notification_id: str) -> bool:
        """Mark a notification as read."""
        if notification_id in self.active_notifications:
            self.active_notifications[notification_id]["read"] = True
            return True
        return False
    
    def get_unread_count(self) -> int:
        """Get count of unread notifications."""
        return sum(1 for n in self.active_notifications.values() if not n.get("read", False))
    
    def get_notifications(self, limit: int = 50, include_read: bool = False) -> List[Dict[str, Any]]:
        """Get recent notifications."""
        notifications = list(self.active_notifications.values())
        
        if not include_read:
            notifications = [n for n in notifications if not n.get("read", False)]
        
        # Sort by timestamp (newest first)
        notifications.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
        
        return notifications[:limit]
    
    def clear_old_notifications(self, hours: int = 24) -> int:
        """Clear notifications older than specified hours."""
        cutoff = datetime.utcnow() - __import__('datetime').timedelta(hours=hours)
        cutoff_str = cutoff.isoformat()
        
        to_remove = [
            nid for nid, n in self.active_notifications.items()
            if n.get("timestamp", "") < cutoff_str
        ]
        
        for nid in to_remove:
            del self.active_notifications[nid]
        
        return len(to_remove)


class WebhookNotifier:
    """Webhook notification handler."""
    
    def __init__(self):
        self.webhooks: Dict[str, str] = {}  # name -> url
    
    def register_webhook(self, name: str, url: str) -> None:
        """Register a webhook endpoint."""
        self.webhooks[name] = url
        logger.info(f"Registered webhook: {name} -> {url}")
    
    def send(self, alert: Any, webhook_name: Optional[str] = None) -> bool:
        """Send alert to webhook."""
        # In production, this would make HTTP POST requests
        # For now, just log the webhook call
        
        if webhook_name and webhook_name in self.webhooks:
            url = self.webhooks[webhook_name]
            logger.info(f"[WEBHOOK] Would POST alert to {url}")
            return True
        
        # Send to all registered webhooks
        for name, url in self.webhooks.items():
            logger.info(f"[WEBHOOK] Would POST alert '{alert.title}' to {name}: {url}")
        
        return True


class Notifier:
    """
    Main notification manager coordinating all notification channels.
    """
    
    def __init__(self):
        self.email_simulator = EmailSimulator()
        self.dashboard = DashboardNotifier()
        self.webhook = WebhookNotifier()
        
        # Notification routing rules
        self.routing_rules: Dict[str, List[NotificationChannel]] = {
            "critical": [NotificationChannel.EMAIL, NotificationChannel.DASHBOARD, NotificationChannel.WEBSOCKET],
            "high": [NotificationChannel.EMAIL, NotificationChannel.DASHBOARD, NotificationChannel.WEBSOCKET],
            "medium": [NotificationChannel.DASHBOARD, NotificationChannel.WEBSOCKET],
            "low": [NotificationChannel.DASHBOARD],
            "info": [NotificationChannel.DASHBOARD]
        }
    
    def notify(self, alert: Any) -> Dict[str, bool]:
        """
        Send alert through appropriate notification channels.
        
        Returns:
            Dict mapping channel names to success status
        """
        severity = alert.severity.value
        channels = self.routing_rules.get(severity, [NotificationChannel.DASHBOARD])
        
        results = {}
        
        for channel in channels:
            try:
                if channel == NotificationChannel.EMAIL:
                    results["email"] = self.email_simulator.send(alert)
                elif channel == NotificationChannel.DASHBOARD:
                    results["dashboard"] = self.dashboard.send(alert)
                elif channel == NotificationChannel.WEBHOOK:
                    results["webhook"] = self.webhook.send(alert)
                elif channel == NotificationChannel.WEBSOCKET:
                    # WebSocket notifications handled by the API layer
                    results["websocket"] = True
                else:
                    results[channel.value] = False
            except Exception as e:
                logger.error(f"Notification failed for {channel.value}: {e}")
                results[channel.value] = False
        
        return results
    
    def set_routing_rules(self, severity: str, channels: List[NotificationChannel]) -> None:
        """Set notification routing rules for a severity level."""
        self.routing_rules[severity] = channels
        logger.info(f"Updated routing rules for {severity}: {[c.value for c in channels]}")
    
    def get_status(self) -> Dict[str, Any]:
        """Get notification system status."""
        return {
            "email_enabled": True,
            "dashboard_enabled": True,
            "webhook_enabled": len(self.webhook.webhooks) > 0,
            "unread_dashboard_notifications": self.dashboard.get_unread_count(),
            "routing_rules": {
                sev: [c.value for c in channels]
                for sev, channels in self.routing_rules.items()
            }
        }


# Singleton instance
_notifier = None

def get_notifier() -> Notifier:
    """Get or create notifier singleton."""
    global _notifier
    if _notifier is None:
        _notifier = Notifier()
    return _notifier
