// A tool's name stands in any Russian sentence as it is. A skill that is an ordinary word ("Сети") would need its case,
// so it is quoted after the word for a skill. The server does the same in application/seo_summary.py.
const isWord = name => /[а-яё]/i.test(name)
export const theSkill = name => isWord(name) ? `навык «${name}»` : name
export const withSkill = name => isWord(name) ? `навыком «${name}»` : name
