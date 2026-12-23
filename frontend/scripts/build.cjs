// react-scripts build without source maps: 3.6 MB in the image that no visitor needs, and the code is public anyway.
process.env.GENERATE_SOURCEMAP = 'false'
require('react-scripts/scripts/build')
