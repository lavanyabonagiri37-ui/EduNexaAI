/* EduNexaAI friendly conversation add-on. No external service required. */
(function () {
  'use strict';
  const replies = [
    [/^(hi|hello|hey|hii|heyy)( there)?[!. ]*$/i, 'Hi there! 😊 What would you like to learn or explore today?'],
    [/^good morning[!. ]*$/i, 'Good morning! ☀️ Hope you have a great day. How can I help you?'],
    [/^good afternoon[!. ]*$/i, 'Good afternoon! 😊 What can I help you with today?'],
    [/^good evening[!. ]*$/i, 'Good evening! 🌙 Ready to learn something new?'],
    [/^(how are you|how r u)[?.! ]*$/i, "I'm doing well, thank you! 😊 How are you? What can I help you with?"],
    [/^(what is your name|who are you)[?.! ]*$/i, "I'm EduNexaAI, your friendly college-information and study assistant. 😊"],
    [/^(thank you|thanks|thx|ty)[!. ]*$/i, "You're very welcome! 😊 Ask me whenever you need a hand."],
    [/^(bye|goodbye|see you|see ya)[!. ]*$/i, 'Goodbye! 👋 Keep learning and have a wonderful day!'],
    [/^(good night)[!. ]*$/i, 'Good night! 🌙 Rest well and take care.'],
    [/^(nice|great|awesome|ok|okay)[!. ]*$/i, "Glad to hear that! 😊 What would you like to do next?"],
    [/^(i am sad|i'm sad|feeling sad|i feel sad)[!. ]*$/i, "I'm sorry you're having a tough moment. 💙 Take things one step at a time. Would you like help with something?"],
    [/^(motivate me|motivation|i need motivation)[!. ]*$/i, 'Small progress every day adds up. Keep going—you do not need to be perfect, just consistent. 🌱']
  ];
  window.CampusFriendly = {
    reply(message) {
      const text = String(message || '').trim();
      for (const [pattern, reply] of replies) if (pattern.test(text)) return reply;
      return null;
    }
  };
})();
