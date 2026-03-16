#!/usr/bin/env python3
"""
邮箱后端抽象基类
"""
import re
import time
from abc import ABC, abstractmethod
from config import EMAIL_CHECK_INTERVAL, MAX_EMAIL_WAIT_TIME


class EmailProvider(ABC):
    """邮箱服务提供商抽象基类"""

    @abstractmethod
    def create_email(self, prefix=None):
        """创建/生成邮箱地址，返回地址字符串"""
        pass

    @abstractmethod
    def get_messages(self, address):
        """获取邮件列表，每项至少含 subject, html, text"""
        pass

    def cleanup(self, address):
        """清理邮件（可选，子类可覆盖）"""
        pass

    def _iter_recent_messages(self, messages):
        """优先处理最新邮件"""
        return reversed(messages or [])

    def find_verification_link(self, messages):
        """从邮件列表中查找 Tavily 验证链接"""
        for msg in self._iter_recent_messages(messages):
            subject = (msg.get("subject") or "").lower()
            if "verify" not in subject and "tavily" not in subject:
                continue

            html = msg.get("html") or ""
            text = msg.get("text") or ""

            # 优先从 HTML href 属性中提取链接
            links = re.findall(r'href="(https?://[^"]+)"', html)
            if not links:
                links = re.findall(r'https?://[^\s"<>\']+', text)

            # 过滤无关链接
            skip_patterns = [
                '.png', '.jpg', '.gif', '.css', '.js',
                'cdn.auth0.com', 'unsubscribe', 'privacy',
                'about:blank', 'auth0.com/#',
            ]
            for link in links:
                link_lower = link.lower()
                if any(p in link_lower for p in skip_patterns):
                    continue
                if "email-verification" in link_lower or "verify" in link_lower or "ticket=" in link_lower:
                    return link.rstrip('#')

        return None

    def find_verification_code(self, messages):
        """从邮件列表中查找 6 位验证码"""
        patterns = [
            r'your code is[^0-9]{0,20}([0-9]{6})',
            r'following code[^0-9]{0,80}([0-9]{6})',
            r'verify your identity[^0-9]{0,120}([0-9]{6})',
            r'\b([0-9]{6})\b',
        ]

        for msg in self._iter_recent_messages(messages):
            subject = msg.get("subject") or ""
            html = msg.get("html") or ""
            text = msg.get("text") or ""

            combined = "\n".join([subject, text, html])
            combined_lower = combined.lower()

            # 限制到明显和验证相关的邮件，降低误提取无关数字的概率
            if not any(keyword in combined_lower for keyword in [
                "verify",
                "identity",
                "code",
                "tavily",
                "auth0",
            ]):
                continue

            for pattern in patterns:
                match = re.search(pattern, combined, re.IGNORECASE | re.DOTALL)
                if match:
                    return match.group(1)

        return None

    def _poll_messages(self, address, extractor, found_label, missing_label, max_wait=None, interval=None):
        """轮询邮件并执行提取逻辑"""
        if interval is None:
            interval = EMAIL_CHECK_INTERVAL
        if max_wait is None:
            max_wait = MAX_EMAIL_WAIT_TIME

        max_retries = max_wait // interval
        print(f"📧 开始检查验证邮件，目标: {address}")
        print(f"⏳ 最大等待 {max_wait} 秒，每 {interval} 秒检查一次")

        for attempt in range(max_retries):
            print(f"🔄 第 {attempt + 1}/{max_retries} 次检查...")

            messages = self.get_messages(address)
            if messages:
                print(f"📋 找到 {len(messages)} 封邮件")
                result = extractor(messages)
                if result:
                    print(f"✅ 找到{found_label}: {result}")
                    return result
                print(missing_label)
            else:
                print("📭 暂无邮件")

            if attempt < max_retries - 1:
                print(f"⏳ 等待 {interval} 秒后重试...")
                time.sleep(interval)

        return None

    def check_for_verification_email(self, address, max_wait=None, interval=None):
        """轮询等待验证邮件，返回验证链接"""
        link = self._poll_messages(
            address,
            self.find_verification_link,
            "验证链接",
            "⚠️ 邮件中未找到验证链接",
            max_wait=max_wait,
            interval=interval,
        )
        if link:
            return link
        print("❌ 超时，未找到验证邮件")
        return None

    def check_for_verification_code(self, address, max_wait=None, interval=None):
        """轮询等待验证邮件，返回 6 位验证码"""
        code = self._poll_messages(
            address,
            self.find_verification_code,
            "验证码",
            "⚠️ 邮件中未找到 6 位验证码",
            max_wait=max_wait,
            interval=interval,
        )
        if code:
            return code
        print("❌ 超时，未找到邮箱验证码")
        return None
